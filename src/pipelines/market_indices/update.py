"""同步市場指數主檔、指數日行情與大盤成交統計／漲跌家數。

對應資料表：
- `info.market_indices`（指數主檔）
- `market.index_prices`（指數日行情：TWSE MI_INDEX 全指數收盤價 + TAIEX/MI_5MINS_INDEX 38 條上市類股開高低收 + TAIEX/MI_5MINS_HIST 1999 年起加權開高低收、TPEx sectinx 開高低收）
- `market.market_statistics`（大盤成交統計與漲跌家數：TWSE MI_INDEX、TPEx afterTrading/highlight）

使用方式：
    python -m src.pipelines.market_indices.update
    python -m src.pipelines.market_indices.update --date 2026-12-24
    python -m src.pipelines.market_indices.update --target taiex --start-date 1999-01-05 --end-date 2004-10-14
    python -m src.pipelines.market_indices.update --target sector_ohlc --start-date 2004-10-15 --skip-existing
    python -m src.pipelines.market_indices.update --market twse --start-date 2009-01-05 --skip-existing
    python -m src.pipelines.market_indices.update --market tpex --start-date 2007-01-02 --skip-existing
"""

from __future__ import annotations

import argparse
from typing import Literal, Sequence

from src.pipelines.utils import (
    add_common_args,
    add_date_args,
    add_market_arg,
    iter_month_starts,
    resolve_date_mode,
    resolve_exchanges,
    resolve_trading_dates,
)
from src.providers import TpexClient, TwseClient
from src.storage import DatabaseConnector, DatabaseFactory, PostgreConfig
from src.utils.logging import LogClient

from ._utils import (
    INDEX_MASTER_CONFLICT_COLUMNS,
    INDEX_MASTER_UPDATE_COLUMNS,
    IndexKey,
    build_index_master_records,
    make_index_key,
    split_index_price_records,
    transform_statistics_rows,
)

TargetLiteral = Literal["all", "indices", "taiex", "sector_ohlc", "statistics"]
TWSE_SECTOR_OHLC_START_DATE = "2004-10-15"


def _fetch_index_id_map(db: DatabaseConnector) -> dict[IndexKey, int]:
    rows = db.execute(
        "SELECT id, exchange, index_type, category, name FROM info.market_indices"
    )
    return {make_index_key(row): int(row["id"]) for row in rows}


def _fetch_existing_dates(
    db: DatabaseConnector,
    *,
    kind: Literal["indices", "statistics"],
    start_date: str,
    end_date: str,
    exchange: str,
) -> set[str]:
    params = {"start_date": start_date, "end_date": end_date, "exchange": exchange}
    if kind == "indices":
        sql = (
            "SELECT DISTINCT p.date FROM market.index_prices p "
            "JOIN info.market_indices m ON m.id = p.index_id "
            "WHERE p.date BETWEEN %(start_date)s AND %(end_date)s "
            "AND m.exchange = %(exchange)s"
        )
    else:
        sql = (
            "SELECT DISTINCT date FROM market.market_statistics "
            "WHERE date BETWEEN %(start_date)s AND %(end_date)s "
            "AND exchange = %(exchange)s"
        )
    rows = db.execute(sql, params)
    return {str(row["date"]) for row in rows}


def _ensure_index_master_ids(
    db: DatabaseConnector,
    rows: Sequence[dict],
    index_id_map: dict[IndexKey, int],
    *,
    batch_size: int,
    dry_run: bool,
) -> int:
    """確保所有指數鍵值皆存在於 info.market_indices，回傳新增／寫入的主檔筆數。"""
    new_master_records = build_index_master_records(
        rows, existing_keys=set(index_id_map.keys())
    )
    if not new_master_records:
        return 0

    if dry_run:
        next_id = max(index_id_map.values(), default=0) + 1
        for rec in new_master_records:
            index_id_map[make_index_key(rec)] = next_id
            next_id += 1
        return len(new_master_records)

    with db.transaction():
        written = db.upsert_many(
            table="market_indices",
            schema="info",
            records=new_master_records,
            conflict_columns=list(INDEX_MASTER_CONFLICT_COLUMNS),
            update_columns=list(INDEX_MASTER_UPDATE_COLUMNS),
            merge_jsonb_columns=("display_name",),
            batch_size=batch_size,
        )
    index_id_map.update(_fetch_index_id_map(db))
    return written


def _upsert_index_prices(
    db: DatabaseConnector,
    rows: Sequence[dict],
    index_id_map: dict[IndexKey, int],
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    batch_size: int,
    dry_run: bool,
) -> int:
    ohlc_records, close_only_records = split_index_price_records(
        rows,
        index_id_map,
        start_date=start_date,
        end_date=end_date,
    )
    if dry_run:
        return len(ohlc_records) + len(close_only_records)

    written = 0
    if close_only_records:
        with db.transaction():
            written += db.upsert_many(
                table="index_prices",
                schema="market",
                records=close_only_records,
                conflict_columns=["index_id", "date"],
                update_columns=["close"],
                batch_size=batch_size,
            )
    if ohlc_records:
        with db.transaction():
            written += db.upsert_many(
                table="index_prices",
                schema="market",
                records=ohlc_records,
                conflict_columns=["index_id", "date"],
                update_columns=["open", "high", "low", "close"],
                batch_size=batch_size,
            )
    return written


def sync_market_indices(
    db: DatabaseConnector,
    *,
    target: TargetLiteral = "all",
    date: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    market: str = "all",
    skip_existing: bool = False,
    batch_size: int = 1000,
    dry_run: bool = False,
    twse_client: TwseClient | None = None,
    tpex_client: TpexClient | None = None,
    log: LogClient | None = None,
) -> dict[str, int]:
    """同步市場指數主檔、指數日行情與大盤統計／漲跌家數。"""
    if target not in ("all", "indices", "taiex", "sector_ohlc", "statistics"):
        raise ValueError(
            f"Invalid target '{target}'. Expected one of: 'all', 'indices', 'taiex', 'sector_ohlc', 'statistics'."
        )

    resolved_start, resolved_end = resolve_date_mode(
        date=date,
        start_date=start_date,
        end_date=end_date,
    )
    exchanges = [
        exch for exch in resolve_exchanges(market) if exch in ("TWSE", "TPEX")
    ]
    twse = twse_client or TwseClient()
    tpex = tpex_client or TpexClient()

    run_indices = target in ("all", "indices")
    run_sector_ohlc = target in ("all", "indices", "sector_ohlc") and "TWSE" in exchanges
    # 2004-10-15 起 MI_5MINS_INDEX 已含完整加權 OHLC；僅在指定 --target taiex 或區間早於 2004-10-15 時補跑 MI_5MINS_HIST
    run_taiex = "TWSE" in exchanges and (
        target == "taiex"
        or (target in ("all", "indices") and resolved_start < TWSE_SECTOR_OHLC_START_DATE)
    )
    run_stats = target in ("all", "statistics")

    summary = {"master": 0, "index_prices": 0, "statistics": 0}
    failed_count = 0

    index_id_map: dict[IndexKey, int] = (
        _fetch_index_id_map(db) if (run_indices or run_sector_ohlc or run_taiex) else {}
    )

    # 1. 每日端點：TWSE MI_INDEX（收盤指數＋大盤統計）、TWSE MI_5MINS_INDEX（38 條類股 OHLC）、TPEx sectinx & highlight
    if run_indices or run_sector_ohlc or run_stats:
        target_dates = resolve_trading_dates(db, resolved_start, resolved_end, log=log)
        existing_twse_idx = (
            _fetch_existing_dates(
                db, kind="indices", start_date=resolved_start, end_date=resolved_end, exchange="TWSE"
            )
            if (skip_existing and (run_indices or run_sector_ohlc) and "TWSE" in exchanges)
            else set()
        )
        existing_twse_stats = (
            _fetch_existing_dates(
                db, kind="statistics", start_date=resolved_start, end_date=resolved_end, exchange="TWSE"
            )
            if (skip_existing and run_stats and "TWSE" in exchanges)
            else set()
        )
        existing_tpex_idx = (
            _fetch_existing_dates(
                db, kind="indices", start_date=resolved_start, end_date=resolved_end, exchange="TPEX"
            )
            if (skip_existing and run_indices and "TPEX" in exchanges)
            else set()
        )
        existing_tpex_stats = (
            _fetch_existing_dates(
                db, kind="statistics", start_date=resolved_start, end_date=resolved_end, exchange="TPEX"
            )
            if (skip_existing and run_stats and "TPEX" in exchanges)
            else set()
        )

        for target_date in target_dates:
            day_indices: list[dict] = []
            day_stats: list[dict] = []

            if "TWSE" in exchanges:
                need_twse_idx = run_indices and not (skip_existing and target_date in existing_twse_idx)
                need_twse_stats = run_stats and not (skip_existing and target_date in existing_twse_stats)
                if need_twse_idx or need_twse_stats:
                    try:
                        if need_twse_idx and need_twse_stats:
                            twse_summary = twse.get_daily_market_summary(date=target_date)
                            day_indices.extend(twse_summary.get("indices", []))
                            day_stats.extend(twse_summary.get("statistics", []))
                        elif need_twse_idx:
                            day_indices.extend(twse.get_market_indices(date=target_date))
                        else:
                            day_stats.extend(twse.get_market_statistics(date=target_date))
                    except Exception:
                        failed_count += 1
                        if log:
                            log.exception(
                                "抓取 TWSE 市場指數／大盤統計失敗",
                                stage="EXTRACT",
                                date=target_date,
                            )

                need_sector_ohlc = (
                    run_sector_ohlc
                    and target_date >= TWSE_SECTOR_OHLC_START_DATE
                    and not (skip_existing and target_date in existing_twse_idx)
                )
                if need_sector_ohlc:
                    try:
                        day_indices.extend(twse.get_sector_indices_ohlc(date=target_date))
                    except Exception:
                        failed_count += 1
                        if log:
                            log.exception(
                                "抓取 TWSE 每 5 秒類股指數開高低收失敗",
                                stage="EXTRACT",
                                date=target_date,
                            )

            if "TPEX" in exchanges:
                if run_indices and not (skip_existing and target_date in existing_tpex_idx):
                    try:
                        day_indices.extend(tpex.get_market_indices(date=target_date))
                    except Exception:
                        failed_count += 1
                        if log:
                            log.exception(
                                "抓取 TPEx 指數開高低收失敗",
                                stage="EXTRACT",
                                date=target_date,
                            )
                if run_stats and not (skip_existing and target_date in existing_tpex_stats):
                    try:
                        day_stats.extend(tpex.get_market_statistics(date=target_date))
                    except Exception:
                        failed_count += 1
                        if log:
                            log.exception(
                                "抓取 TPEx 大盤彙總統計失敗",
                                stage="EXTRACT",
                                date=target_date,
                            )

            if day_indices:
                summary["master"] += _ensure_index_master_ids(
                    db,
                    day_indices,
                    index_id_map,
                    batch_size=batch_size,
                    dry_run=dry_run,
                )
                summary["index_prices"] += _upsert_index_prices(
                    db,
                    day_indices,
                    index_id_map,
                    batch_size=batch_size,
                    dry_run=dry_run,
                )

            if day_stats:
                stat_records = transform_statistics_rows(day_stats)
                if stat_records:
                    if dry_run:
                        summary["statistics"] += len(stat_records)
                    else:
                        with db.transaction():
                            summary["statistics"] += db.upsert_many(
                                table="market_statistics",
                                schema="market",
                                records=stat_records,
                                conflict_columns=["exchange", "date"],
                                batch_size=batch_size,
                            )

    # 2. TWSE 加權指數開高低收（TAIEX/MI_5MINS_HIST，按月查詢，補齊 open/high/low/close）
    if run_taiex:
        month_dates = iter_month_starts(resolved_start, resolved_end)
        existing_taiex_months: set[str] = set()
        if skip_existing and target == "taiex":
            existing_taiex_dates = _fetch_existing_dates(
                db, kind="indices", start_date=resolved_start, end_date=resolved_end, exchange="TWSE"
            )
            existing_taiex_months = {d[:7] for d in existing_taiex_dates}

        taiex_rows: list[dict] = []
        for month_date in month_dates:
            if skip_existing and target == "taiex" and month_date[:7] in existing_taiex_months:
                continue
            try:
                taiex_rows.extend(twse.get_taiex_ohlc(date=month_date))
            except Exception:
                failed_count += 1
                if log:
                    log.exception(
                        "抓取 TWSE 加權指數開高低收失敗",
                        stage="EXTRACT",
                        month=month_date[:7],
                    )

        if taiex_rows:
            summary["master"] += _ensure_index_master_ids(
                db,
                taiex_rows,
                index_id_map,
                batch_size=batch_size,
                dry_run=dry_run,
            )
            summary["index_prices"] += _upsert_index_prices(
                db,
                taiex_rows,
                index_id_map,
                start_date=resolved_start,
                end_date=resolved_end,
                batch_size=batch_size,
                dry_run=dry_run,
            )

    if log:
        log.info(
            "市場指數與大盤統計同步結束",
            stage="LOAD" if not dry_run else "DRY_RUN",
            master=summary["master"],
            index_prices=summary["index_prices"],
            statistics=summary["statistics"],
            failed_count=failed_count,
        )

    return summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Sync market indices (info.market_indices, market.index_prices) "
            "and daily market statistics/breadth (market.market_statistics)."
        )
    )
    parser.add_argument(
        "--target",
        choices=("all", "indices", "taiex", "sector_ohlc", "statistics"),
        default="all",
        help="Target dataset(s) to sync (default: all).",
    )
    add_date_args(parser)
    add_market_arg(parser, choices=("all", "twse", "tpex"), default="all")
    add_common_args(parser)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = PostgreConfig.from_env(env_file=args.env_file)

    with LogClient("market_indices", level=args.log_level) as log:
        try:
            with DatabaseFactory.get_connector(config) as db:
                sync_market_indices(
                    db,
                    target=args.target,
                    date=args.date,
                    start_date=args.start_date,
                    end_date=args.end_date,
                    market=args.market,
                    skip_existing=args.skip_existing,
                    batch_size=args.batch_size,
                    dry_run=args.dry_run,
                    log=log,
                )
        except Exception:
            log.exception("market_indices pipeline 執行失敗", stage="RUN")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
