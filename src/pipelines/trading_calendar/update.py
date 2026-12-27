"""同步市場交易日曆至 info.trading_calendar（供每日排程啟動前預判開休市與歷史回補精準涵蓋週六補班日）。

支援兩種同步模式：
1. 年度行事曆模式（預設）：抓取 TWSE 官方開休市日期表 (holidaySchedule)，預設同步當年與明年完整 365/366 天日曆。
2. 歷史真實開盤日模式 (`--history`)：以 TWSE 加權指數開盤紀錄 (TAIEX/MI_5MINS_HIST，最早 1999-01-05)
   展開歷史真實交易日曆，自動涵蓋 2018 年以前全部週六補班開盤日並標記所有國定假日與颱風假；
   若已同步過 `market_indices --target taiex`，可加 `--from-db` 直接從資料庫零請求建置。

使用方式：
    python -m src.pipelines.trading_calendar.update
    python -m src.pipelines.trading_calendar.update --years 2025 2026 2027
    python -m src.pipelines.trading_calendar.update --history --start-date 1999-01-05 --end-date 2025-12-31
    python -m src.pipelines.trading_calendar.update --history --from-db --start-date 1999-01-05
"""

from __future__ import annotations

import argparse
from typing import Sequence

from src.pipelines.utils import (
    add_common_args,
    iter_month_starts,
    today_taipei,
)
from src.providers import TwseClient
from src.storage import DatabaseConnector, DatabaseFactory, PostgreConfig
from src.utils.logging import LogClient

from ._utils import build_calendar_from_history, build_calendar_from_holidays


def _fetch_taiex_dates_from_db(
    db: DatabaseConnector,
    *,
    start_date: str,
    end_date: str,
) -> set[str]:
    rows = db.execute(
        "SELECT p.date FROM market.index_prices p "
        "JOIN info.market_indices m ON m.id = p.index_id "
        "WHERE m.exchange = 'TWSE' AND m.index_type = 'price' "
        "AND m.category = 'TWSE' AND m.name = '發行量加權股價指數' "
        "AND p.date BETWEEN %(start_date)s AND %(end_date)s",
        {"start_date": start_date, "end_date": end_date},
    )
    return {str(row["date"]) for row in rows}


def sync_trading_calendar(
    db: DatabaseConnector,
    *,
    years: Sequence[int] | None = None,
    history: bool = False,
    from_db: bool = False,
    start_date: str | None = None,
    end_date: str | None = None,
    exchange: str = "TWSE",
    batch_size: int = 1000,
    dry_run: bool = False,
    twse_client: TwseClient | None = None,
    log: LogClient | None = None,
) -> int:
    """同步官方年度開休市行事曆或歷史真實交易日曆至 info.trading_calendar。"""
    twse = twse_client or TwseClient()
    records: list[dict] = []

    if history:
        resolved_start = start_date or "1999-01-05"
        resolved_end = end_date or today_taipei()
        if from_db:
            trading_dates = _fetch_taiex_dates_from_db(
                db, start_date=resolved_start, end_date=resolved_end
            )
            if log:
                log.info(
                    "從資料庫加權指數讀取歷史開盤日",
                    stage="EXTRACT",
                    start_date=resolved_start,
                    end_date=resolved_end,
                    trading_days=len(trading_dates),
                )
        else:
            month_dates = iter_month_starts(resolved_start, resolved_end)
            trading_dates: set[str] = set()
            for month_date in month_dates:
                rows = twse.get_taiex_ohlc(date=month_date)
                for row in rows:
                    d_str = str(row.get("date") or "")
                    if resolved_start <= d_str <= resolved_end:
                        trading_dates.add(d_str)
            if log:
                log.info(
                    "從 TWSE MI_5MINS_HIST 抓取歷史開盤日完成",
                    stage="EXTRACT",
                    months=len(month_dates),
                    trading_days=len(trading_dates),
                )

        if not trading_dates:
            if log:
                log.warning("查無歷史開盤日期，略過寫入交易日曆", stage="TRANSFORM")
            return 0

        records = build_calendar_from_history(
            resolved_start,
            resolved_end,
            trading_dates,
            exchange=exchange.upper(),
        )
    else:
        if years:
            target_years = sorted({int(y) for y in years})
        else:
            cur_year = int(today_taipei()[:4])
            target_years = [cur_year, cur_year + 1]

        for yr in target_years:
            holiday_rows = twse.get_holiday_schedule(year=yr)
            if not holiday_rows:
                if log:
                    log.warning(
                        "TWSE 尚未提供該年度開休市日期表，略過",
                        stage="EXTRACT",
                        year=yr,
                    )
                continue
            records.extend(
                build_calendar_from_holidays(
                    year=yr,
                    holiday_rows=holiday_rows,
                    exchange=exchange.upper(),
                )
            )

    if not records:
        return 0

    if dry_run:
        if log:
            log.info(
                "Dry-run 模式：略過寫入交易日曆",
                stage="DRY_RUN",
                rows=len(records),
            )
        return len(records)

    with db.transaction():
        written = db.upsert_many(
            table="trading_calendar",
            schema="info",
            records=records,
            conflict_columns=["exchange", "date"],
            batch_size=batch_size,
        )

    if log:
        log.info(
            "市場交易日曆寫入完成",
            stage="LOAD",
            table="info.trading_calendar",
            rows=written,
        )

    return written


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Sync market trading calendar into info.trading_calendar."
    )
    parser.add_argument(
        "--years",
        nargs="+",
        type=int,
        default=None,
        help="Target calendar years for TWSE holidaySchedule (default: current & next year).",
    )
    parser.add_argument(
        "--history",
        action="store_true",
        help="Build historical true trading calendar from TAIEX/MI_5MINS_HIST (includes Saturday makeup sessions).",
    )
    parser.add_argument(
        "--from-db",
        action="store_true",
        help="With --history, read TAIEX trading dates from market.index_prices instead of calling TWSE API.",
    )
    parser.add_argument(
        "--start-date",
        default=None,
        help="Start ISO date YYYY-MM-DD for --history mode (default: 1999-01-05).",
    )
    parser.add_argument(
        "--end-date",
        default=None,
        help="End ISO date YYYY-MM-DD for --history mode (default: today).",
    )
    add_common_args(parser)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = PostgreConfig.from_env(env_file=args.env_file)

    with LogClient("trading_calendar", level=args.log_level) as log:
        try:
            with DatabaseFactory.get_connector(config) as db:
                sync_trading_calendar(
                    db,
                    years=args.years,
                    history=args.history,
                    from_db=args.from_db,
                    start_date=args.start_date,
                    end_date=args.end_date,
                    batch_size=args.batch_size,
                    dry_run=args.dry_run,
                    log=log,
                )
        except Exception:
            log.exception("trading_calendar pipeline 執行失敗", stage="RUN")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
