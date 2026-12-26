"""同步個股日成交資訊（OHLCV + 成交金額）至 market.stock_prices。

支援兩種抓取模式（預設 `--mode auto`）：
- 全市場日行情模式（`daily`，未指定 `--symbols` 時自動啟用）：
  使用 TWSE `MI_INDEX`（自 2004-02-11 起）與 TPEx `dailyQuotes`（自 2007-04-23 起），
  每個交易日僅需 2 次請求即可更新全市場，支援單日更新與區間回補（自動跳過六日）。
- 個股月行情模式（`symbol`，指定 `--symbols` 時自動啟用）：
  使用 TWSE `STOCK_DAY`（自 2010-01-04 起）與 TPEx `tradingStock`（自 1994-01-05 起），
  適合單一／少數個股回補或補抓 2007 年前上櫃歷史股價。

使用方式：
    python -m src.pipelines.stock_prices.update
    python -m src.pipelines.stock_prices.update --start-date 2004-02-11 --end-date 2026-12-25 --skip-existing
    python -m src.pipelines.stock_prices.update --date 2026-12-20 --symbols 2330 6118
    python -m src.pipelines.stock_prices.update --symbols 2330 --start-date 2004-02-11 --end-date 2009-12-31 --mode daily
"""

from __future__ import annotations

import argparse
from typing import Literal, Sequence

from src.pipelines.utils import (
    add_common_args,
    add_date_args,
    add_market_arg,
    add_symbol_args,
    add_types_arg,
    attach_symbol_id,
    fetch_existing_dates_by_symbol,
    fetch_existing_market_dates,
    fetch_target_stocks,
    iter_month_starts,
    parse_csv_list,
    resolve_date_mode,
    resolve_trading_dates,
)
from src.providers import TpexClient, TwseClient
from src.storage import DatabaseConnector, DatabaseFactory, PostgreConfig
from src.utils.logging import LogClient

from ._utils import (
    DEFAULT_PRICE_TYPES,
    transform_daily_price_rows,
    transform_price_rows,
)

ModeLiteral = Literal["auto", "daily", "symbol"]


def _fetch_month_prices(
    *,
    exchange: str,
    symbol: str,
    month_date: str,
    twse_client: TwseClient,
    tpex_client: TpexClient,
) -> list[dict]:
    if exchange == "TWSE":
        return twse_client.get_stock_price(symbol=symbol, date=month_date)
    if exchange == "TPEX":
        return tpex_client.get_stock_price(symbol=symbol, date=month_date)
    return []


def _sync_by_daily_market(
    db: DatabaseConnector,
    *,
    resolved_start: str,
    resolved_end: str,
    market: str,
    targets: Sequence[dict],
    symbols_specified: bool,
    skip_existing: bool,
    batch_size: int,
    dry_run: bool,
    twse: TwseClient,
    tpex: TpexClient,
    log: LogClient | None,
) -> int:
    """以全市場日行情端點（TWSE MI_INDEX / TPEx dailyQuotes）逐交易日同步。"""
    target_dates = resolve_trading_dates(db, resolved_start, resolved_end, log=log)
    if not target_dates:
        if log:
            log.info(
                "指定日期區間內無開盤交易日（休市／週末），略過",
                stage="PRECHECK",
                start_date=resolved_start,
                end_date=resolved_end,
            )
        return 0

    supported_targets = [
        row for row in targets if str(row["exchange"]).upper() in ("TWSE", "TPEX")
    ]
    if not supported_targets:
        if log:
            log.warning("查無可同步的上市/上櫃目標標的，略過", stage="EXTRACT")
        return 0

    symbol_id_map = {
        str(row["symbol"]): int(row["id"]) for row in supported_targets
    }

    if market == "all":
        present_exchanges = {str(row["exchange"]).upper() for row in supported_targets}
        markets_to_fetch = tuple(
            mkt
            for mkt, exch in (("twse", "TWSE"), ("tpex", "TPEX"))
            if exch in present_exchanges
        )
    else:
        markets_to_fetch = (market.strip().lower(),)

    existing_dates: set[str] = set()
    if skip_existing and not symbols_specified:
        existing_dates = fetch_existing_market_dates(
            db,
            "stock_prices",
            schema="market",
            start_date=resolved_start,
            end_date=resolved_end,
            market=market,
        )

    if log:
        log.info(
            "開始以全市場日行情模式同步個股日成交資訊",
            stage="EXTRACT",
            target_count=len(supported_targets),
            dates=len(target_dates),
            markets=",".join(markets_to_fetch),
            start_date=resolved_start,
            end_date=resolved_end,
            skip_existing=skip_existing,
        )

    total_written = 0
    failed_count = 0

    for target_date in target_dates:
        if skip_existing and not symbols_specified and target_date in existing_dates:
            continue

        day_raw: list[dict] = []
        for mkt in markets_to_fetch:
            try:
                rows = (
                    twse.get_daily_stock_prices(date=target_date)
                    if mkt == "twse"
                    else tpex.get_daily_stock_prices(date=target_date)
                )
                day_raw.extend(rows)
            except Exception:
                failed_count += 1
                if log:
                    log.exception(
                        "抓取全市場日成交資訊失敗",
                        stage="EXTRACT",
                        market=mkt,
                        date=target_date,
                    )

        if not day_raw:
            if log:
                log.warning(
                    "該日期無日成交資訊（可能休市），略過",
                    stage="EXTRACT",
                    date=target_date,
                )
            continue

        matched, _ = attach_symbol_id(
            day_raw, symbol_id_map, log=log if not symbols_specified else None, stage="TRANSFORM"
        )
        records = transform_daily_price_rows(matched)
        if not records:
            continue

        if dry_run:
            total_written += len(records)
            continue

        with db.transaction():
            written = db.upsert_many(
                table="stock_prices",
                schema="market",
                records=records,
                conflict_columns=["symbol_id", "date"],
                batch_size=batch_size,
            )
        total_written += written

        if log:
            log.info(
                "全市場日成交資訊寫入完成",
                stage="LOAD",
                date=target_date,
                rows=written,
            )

    if log:
        log.info(
            "個股日成交資訊同步結束",
            stage="LOAD" if not dry_run else "DRY_RUN",
            mode="daily",
            rows=total_written,
            failed_count=failed_count,
        )

    return total_written


def _sync_by_symbol_month(
    db: DatabaseConnector,
    *,
    resolved_start: str,
    resolved_end: str,
    is_range_mode: bool,
    targets: Sequence[dict],
    skip_existing: bool,
    batch_size: int,
    dry_run: bool,
    twse: TwseClient,
    tpex: TpexClient,
    log: LogClient | None,
) -> int:
    """以個股月行情端點（TWSE STOCK_DAY / TPEx tradingStock）逐檔逐月同步。"""
    month_dates = iter_month_starts(resolved_start, resolved_end)

    if log:
        log.info(
            "開始以個股月行情模式同步個股日成交資訊",
            stage="EXTRACT",
            target_count=len(targets),
            months=len(month_dates),
            start_date=resolved_start,
            end_date=resolved_end,
            skip_existing=skip_existing,
        )

    total_written = 0
    failed_count = 0

    for stock in targets:
        symbol = str(stock["symbol"])
        symbol_id = int(stock["id"])
        stock_exchange = str(stock["exchange"]).upper()
        if stock_exchange not in ("TWSE", "TPEX"):
            if log:
                log.warning(
                    "目前不支援此交易所的日成交資訊 API，略過",
                    stage="EXTRACT",
                    symbol=symbol,
                    exchange=stock_exchange,
                )
            continue

        existing_months: set[str] = set()
        if skip_existing:
            existing_dates = fetch_existing_dates_by_symbol(
                db,
                symbol_id=symbol_id,
                start_date=f"{month_dates[0][:7]}-01",
                end_date=resolved_end,
            )
            existing_months = {d[:7] for d in existing_dates}

        symbol_records: list[dict] = []
        for month_date in month_dates:
            month_key = month_date[:7]
            if skip_existing and month_key in existing_months:
                continue

            try:
                raw_rows = _fetch_month_prices(
                    exchange=stock_exchange,
                    symbol=symbol,
                    month_date=month_date,
                    twse_client=twse,
                    tpex_client=tpex,
                )
                symbol_records.extend(
                    transform_price_rows(
                        raw_rows,
                        symbol_id,
                        start_date=resolved_start if is_range_mode else None,
                        end_date=resolved_end if is_range_mode else None,
                    )
                )
            except Exception:
                failed_count += 1
                if log:
                    log.exception(
                        "抓取個股月成交資訊失敗",
                        stage="EXTRACT",
                        symbol=symbol,
                        month=month_key,
                    )

        if not symbol_records:
            continue

        if dry_run:
            total_written += len(symbol_records)
            continue

        with db.transaction():
            written = db.upsert_many(
                table="stock_prices",
                schema="market",
                records=symbol_records,
                conflict_columns=["symbol_id", "date"],
                batch_size=batch_size,
            )
        total_written += written

    if log:
        log.info(
            "個股日成交資訊同步結束",
            stage="LOAD" if not dry_run else "DRY_RUN",
            mode="symbol",
            rows=total_written,
            failed_count=failed_count,
        )

    return total_written


def sync_stock_prices(
    db: DatabaseConnector,
    *,
    date: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    market: str = "all",
    types: Sequence[str] | None = DEFAULT_PRICE_TYPES,
    symbols: Sequence[str] | None = None,
    mode: ModeLiteral = "auto",
    only_active: bool = False,
    only_tradable: bool = False,
    skip_existing: bool = False,
    batch_size: int = 1000,
    dry_run: bool = False,
    twse_client: TwseClient | None = None,
    tpex_client: TpexClient | None = None,
    log: LogClient | None = None,
) -> int:
    """抓取指定日期或日期區間的個股日成交資訊並 upsert 至 market.stock_prices。"""
    if mode not in ("auto", "daily", "symbol"):
        raise ValueError(
            f"Invalid mode '{mode}'. Expected one of: 'auto', 'daily', 'symbol'."
        )

    resolved_start, resolved_end = resolve_date_mode(
        date=date,
        start_date=start_date,
        end_date=end_date,
    )
    is_range_mode = start_date is not None

    twse = twse_client or TwseClient()
    tpex = tpex_client or TpexClient()

    type_filter = (
        None
        if not types or any(t.strip().lower() == "all" for t in types)
        else list(types)
    )
    targets = fetch_target_stocks(
        db,
        market=market,
        types=type_filter,
        symbols=symbols,
        only_active=only_active,
        only_tradable=only_tradable,
    )

    effective_mode = ("symbol" if symbols else "daily") if mode == "auto" else mode
    if effective_mode == "daily":
        return _sync_by_daily_market(
            db,
            resolved_start=resolved_start,
            resolved_end=resolved_end,
            market=market,
            targets=targets,
            symbols_specified=bool(symbols),
            skip_existing=skip_existing,
            batch_size=batch_size,
            dry_run=dry_run,
            twse=twse,
            tpex=tpex,
            log=log,
        )

    return _sync_by_symbol_month(
        db,
        resolved_start=resolved_start,
        resolved_end=resolved_end,
        is_range_mode=is_range_mode,
        targets=targets,
        skip_existing=skip_existing,
        batch_size=batch_size,
        dry_run=dry_run,
        twse=twse,
        tpex=tpex,
        log=log,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Sync daily stock prices (OHLCV + value) into market.stock_prices."
    )
    add_date_args(parser)
    add_market_arg(parser, choices=("all", "twse", "tpex"), default="all")
    add_types_arg(parser, default=DEFAULT_PRICE_TYPES)
    add_symbol_args(parser)
    parser.add_argument(
        "--mode",
        choices=("auto", "daily", "symbol"),
        default="auto",
        help=(
            "Fetch strategy: 'daily' uses market-wide MI_INDEX/dailyQuotes, "
            "'symbol' uses per-stock monthly STOCK_DAY/tradingStock, "
            "'auto' picks 'symbol' when --symbols is given else 'daily' (default: auto)."
        ),
    )
    add_common_args(parser)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    symbols = parse_csv_list(args.symbols)
    types = parse_csv_list(args.types)
    config = PostgreConfig.from_env(env_file=args.env_file)

    with LogClient("stock_prices", level=args.log_level) as log:
        try:
            with DatabaseFactory.get_connector(config) as db:
                sync_stock_prices(
                    db,
                    date=args.date,
                    start_date=args.start_date,
                    end_date=args.end_date,
                    market=args.market,
                    types=types,
                    symbols=symbols,
                    mode=args.mode,
                    only_active=args.only_active,
                    only_tradable=args.only_tradable,
                    skip_existing=args.skip_existing,
                    batch_size=args.batch_size,
                    dry_run=args.dry_run,
                    log=log,
                )
        except Exception:
            log.exception("stock_prices pipeline 執行失敗", stage="RUN")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
