"""跨 Pipeline 共用的資料庫查詢與 symbol_id 轉換工具。"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Mapping, Sequence

from src.storage import DatabaseConnector
from src.utils.logging import LogClient

from .dates import iter_weekdays, today_taipei

MARKET_TO_EXCHANGE: dict[str, str] = {
    "twse": "TWSE",
    "tpex": "TPEX",
    "esb": "ESB",
    "上市": "TWSE",
    "上市臺灣創新板": "TWSE",
    "臺灣創新板": "TWSE",
    "創新板": "TWSE",
    "上櫃": "TPEX",
    "興櫃": "ESB",
}

EXCHANGE_CODES: dict[str, list[str]] = {
    "all": ["TWSE", "TPEX", "ESB"],
    "twse": ["TWSE"],
    "tpex": ["TPEX"],
    "esb": ["ESB"],
}


def normalize_exchange(raw_market: str) -> str:
    """將 Provider 回傳的中文市場別（上市/上櫃/興櫃）或英文別名正規化為大寫交易所代碼（TWSE/TPEX/ESB）。"""
    cleaned = str(raw_market or "").strip()
    if not cleaned:
        return ""
    return MARKET_TO_EXCHANGE.get(cleaned.lower(), MARKET_TO_EXCHANGE.get(cleaned, cleaned.upper()))


def resolve_exchanges(market: str) -> list[str]:
    """將 CLI market 參數轉換為 info.stocks_list.exchange 的英文代碼清單。"""
    key = market.strip().lower()
    if key in EXCHANGE_CODES:
        return list(EXCHANGE_CODES[key])
    raise ValueError(
        f"Invalid market '{market}'. Expected one of: 'all', 'twse', 'tpex', 'esb'."
    )


def fetch_target_stocks(
    db: DatabaseConnector,
    *,
    market: str = "all",
    types: Sequence[str] | None = None,
    symbols: Sequence[str] | None = None,
    only_active: bool = False,
    only_tradable: bool = False,
) -> list[dict[str, Any]]:
    """依 priority DESC, id ASC 查詢 info.stocks_list 待更新股票清單。"""
    conditions: list[str] = []
    params: dict[str, Any] = {}

    market_key = market.strip().lower()
    if market_key != "all":
        exchanges = resolve_exchanges(market_key)
        conditions.append("exchange = ANY(%(exchanges)s)")
        params["exchanges"] = exchanges

    if types:
        conditions.append("type = ANY(%(types)s)")
        params["types"] = [t.strip() for t in types if t.strip()]

    if symbols:
        conditions.append("symbol = ANY(%(symbols)s)")
        params["symbols"] = [s.strip() for s in symbols if s.strip()]

    if only_active:
        conditions.append("is_active = TRUE")

    if only_tradable:
        conditions.append("is_tradable = TRUE")

    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    sql = (
        "SELECT id, symbol, exchange, type, priority "
        f"FROM info.stocks_list {where_clause} "
        "ORDER BY priority DESC, id ASC"
    )
    return db.execute(sql, params or None)


def fetch_symbol_id_map(
    db: DatabaseConnector,
    *,
    market: str = "all",
    types: Sequence[str] | None = None,
    only_active: bool = False,
) -> dict[str, int]:
    """查詢 info.stocks_list 並建立 {symbol: id} 對照表。"""
    stocks = fetch_target_stocks(
        db,
        market=market,
        types=types,
        only_active=only_active,
    )
    return {str(row["symbol"]): int(row["id"]) for row in stocks}


def attach_symbol_id(
    rows: Sequence[Mapping[str, Any]],
    symbol_id_map: Mapping[str, int],
    *,
    log: LogClient | None = None,
    stage: str = "TRANSFORM",
) -> tuple[list[dict[str, Any]], list[str]]:
    """將每筆資料的 symbol 轉換為 symbol_id；不在主表者略過並回傳遺失代號清單。"""
    matched: list[dict[str, Any]] = []
    skipped_symbols: list[str] = []
    seen_skipped: set[str] = set()

    for row in rows:
        symbol = str(row.get("symbol", "")).strip()
        symbol_id = symbol_id_map.get(symbol)
        if symbol_id is None:
            if symbol and symbol not in seen_skipped:
                seen_skipped.add(symbol)
                skipped_symbols.append(symbol)
            continue

        item = dict(row)
        item["symbol_id"] = symbol_id
        matched.append(item)

    if skipped_symbols and log is not None:
        sample = ",".join(skipped_symbols[:10])
        log.warning(
            "部分證券代號不存在於 info.stocks_list，已略過",
            stage=stage,
            skipped_count=len(skipped_symbols),
            sample=sample,
        )

    return matched, skipped_symbols


def fetch_existing_market_dates(
    db: DatabaseConnector,
    table: str,
    *,
    schema: str,
    start_date: str,
    end_date: str,
    market: str = "all",
) -> set[str]:
    """查詢指定市場資料表在日期區間內已存在資料的交易日集合（供 --skip-existing 使用）。"""
    allowed_tables = {
        ("market", "stock_prices"),
        ("market", "institutional_investors"),
        ("market", "margin_trading"),
        ("fundamental", "exright_results"),
    }
    if (schema, table) not in allowed_tables:
        raise ValueError(f"Unsupported table for date lookup: {schema}.{table}")

    params: dict[str, Any] = {
        "start_date": start_date,
        "end_date": end_date,
    }
    market_key = market.strip().lower()
    if market_key != "all":
        exchanges = resolve_exchanges(market_key)
        params["exchanges"] = exchanges
        sql = (
            f"SELECT DISTINCT t.date FROM {schema}.{table} t "
            "JOIN info.stocks_list s ON s.id = t.symbol_id "
            "WHERE t.date BETWEEN %(start_date)s AND %(end_date)s "
            "AND s.exchange = ANY(%(exchanges)s)"
        )
    else:
        sql = (
            f"SELECT DISTINCT date FROM {schema}.{table} "
            "WHERE date BETWEEN %(start_date)s AND %(end_date)s"
        )

    rows = db.execute(sql, params)
    return {str(row["date"]) for row in rows}


def fetch_existing_dates_by_symbol(
    db: DatabaseConnector,
    *,
    symbol_id: int,
    start_date: str,
    end_date: str,
) -> set[str]:
    """查詢單一股票於 market.stock_prices 區間內已存在的日期集合（供回補跳過已抓月份）。"""
    rows = db.execute(
        "SELECT date FROM market.stock_prices "
        "WHERE symbol_id = %(symbol_id)s "
        "AND date BETWEEN %(start_date)s AND %(end_date)s",
        {
            "symbol_id": symbol_id,
            "start_date": start_date,
            "end_date": end_date,
        },
    )
    return {str(row["date"]) for row in rows}


def resolve_trading_dates(
    db: DatabaseConnector,
    start_date: str,
    end_date: str,
    *,
    exchange: str = "TWSE",
    log: LogClient | None = None,
) -> list[str]:
    """
    查詢 info.trading_calendar 取得 [start_date, end_date] 區間內的實際開盤交易日清單：
    - 日曆表有紀錄者以 `is_trading_day` 為準（含 2018 年前週六補班開盤日，並跳過所有國定假日與颱風假）。
    - 日曆表無紀錄的日期（或尚未建表時）自動安全退回平日判斷（週一～週五），避免漏抓。
    """
    start = date.fromisoformat(start_date.strip())
    end = date.fromisoformat(end_date.strip())
    if start > end:
        raise ValueError(
            f"start_date ({start_date}) cannot be after end_date ({end_date})."
        )

    cal_map: dict[str, bool] = {}
    try:
        rows = db.execute(
            "SELECT date, is_trading_day FROM info.trading_calendar "
            "WHERE exchange = %(exchange)s "
            "AND date BETWEEN %(start_date)s AND %(end_date)s",
            {
                "exchange": exchange.strip().upper(),
                "start_date": start_date.strip(),
                "end_date": end_date.strip(),
            },
        )
        cal_map = {str(row["date"]): bool(row["is_trading_day"]) for row in rows}
    except Exception:
        if log:
            log.warning(
                "讀取 info.trading_calendar 失敗，將退回平日判斷 (iter_weekdays)",
                stage="PRECHECK",
            )
        return iter_weekdays(start_date, end_date)

    if not cal_map:
        return iter_weekdays(start_date, end_date)

    trading_dates: list[str] = []
    cur = start
    while cur <= end:
        iso = cur.isoformat()
        if iso in cal_map:
            if cal_map[iso]:
                trading_dates.append(iso)
        elif cur.weekday() < 5:
            trading_dates.append(iso)
        cur += timedelta(days=1)

    return trading_dates


def log_missing_daily_data(
    log: LogClient | None,
    *,
    dataset: str,
    target_date: str,
) -> None:
    """記錄「交易日卻查無資料」的情境，並依日期區分嚴重程度。

    - 目標日為今日（或未來）：多半是官方尚未公布（例如 13:35 就去抓盤後報表），
      以 INFO 記錄並等待下一輪排程重試，不視為異常。
    - 目標日為過去交易日：可能是颱風休市或資料源缺漏，以 WARNING 記錄供事後追查。
    """
    if log is None:
        return
    if target_date >= today_taipei():
        log.info(
            f"官方尚未公布當日{dataset}，待下一輪排程重試",
            stage="EXTRACT",
            date=target_date,
        )
        return
    log.warning(
        f"該交易日查無{dataset}（可能颱風休市或資料源缺漏），略過",
        stage="EXTRACT",
        date=target_date,
    )


def is_trading_day(
    db: DatabaseConnector,
    target_date: str,
    *,
    exchange: str = "TWSE",
    log: LogClient | None = None,
) -> bool:
    """啟動前預判指定日期是否為開盤交易日（查 info.trading_calendar，無資料時退回平日判斷）。"""
    return bool(
        resolve_trading_dates(
            db,
            target_date,
            target_date,
            exchange=exchange,
            log=log,
        )
    )
