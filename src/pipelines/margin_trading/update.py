"""同步融資融券與借券賣出日報至 market.margin_trading。

支援單日更新與日期區間回補（自動跳過六日）：
    python -m src.pipelines.margin_trading.update
    python -m src.pipelines.margin_trading.update --date 2026-12-20
    python -m src.pipelines.margin_trading.update --start-date 2026-12-01 --end-date 2026-12-20 --skip-existing
"""

from __future__ import annotations

import argparse
from typing import Sequence

from src.pipelines.utils import (
    add_common_args,
    add_date_args,
    add_market_arg,
    attach_symbol_id,
    fetch_existing_market_dates,
    fetch_symbol_id_map,
    log_missing_daily_data,
    resolve_date_mode,
    resolve_trading_dates,
)
from src.providers import TpexClient, TwseClient
from src.storage import DatabaseConnector, DatabaseFactory, PostgreConfig
from src.utils.logging import LogClient

from ._utils import transform_margin_rows


def sync_margin_trading(
    db: DatabaseConnector,
    *,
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
) -> int:
    """抓取單日或區間的上市/上櫃融資融券與借券明細並 upsert 至 market.margin_trading。"""
    resolved_start, resolved_end = resolve_date_mode(
        date=date,
        start_date=start_date,
        end_date=end_date,
    )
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

    existing_dates: set[str] = set()
    if skip_existing:
        existing_dates = fetch_existing_market_dates(
            db,
            "margin_trading",
            schema="market",
            start_date=resolved_start,
            end_date=resolved_end,
            market=market,
        )

    symbol_id_map = fetch_symbol_id_map(db, market=market)
    twse = twse_client or TwseClient()
    tpex = tpex_client or TpexClient()

    markets_to_fetch = ("twse", "tpex") if market == "all" else (market,)
    total_written = 0
    failed_count = 0

    for target_date in target_dates:
        if skip_existing and target_date in existing_dates:
            continue

        day_raw: list[dict] = []
        for mkt in markets_to_fetch:
            try:
                rows = (
                    twse.get_margin_trading(date=target_date)
                    if mkt == "twse"
                    else tpex.get_margin_trading(date=target_date)
                )
                day_raw.extend(rows)
            except Exception:
                failed_count += 1
                if log:
                    log.exception(
                        "抓取融資融券資料失敗",
                        stage="EXTRACT",
                        market=mkt,
                        date=target_date,
                    )

        if not day_raw:
            log_missing_daily_data(log, dataset="融資融券資料", target_date=target_date)
            continue

        matched, _ = attach_symbol_id(day_raw, symbol_id_map, log=log, stage="TRANSFORM")
        records = transform_margin_rows(matched)
        if not records:
            continue

        if dry_run:
            total_written += len(records)
            continue

        with db.transaction():
            written = db.upsert_many(
                table="margin_trading",
                schema="market",
                records=records,
                conflict_columns=["symbol_id", "date"],
                batch_size=batch_size,
            )
        total_written += written

        if log:
            log.info(
                "融資融券資料寫入完成",
                stage="LOAD",
                date=target_date,
                rows=written,
            )

    if log:
        log.info(
            "融資融券同步結束",
            stage="LOAD" if not dry_run else "DRY_RUN",
            rows=total_written,
            failed_count=failed_count,
        )

    return total_written


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Sync margin trading and SBL data into market.margin_trading."
    )
    add_date_args(parser)
    add_market_arg(parser, choices=("all", "twse", "tpex"), default="all")
    add_common_args(parser)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = PostgreConfig.from_env(env_file=args.env_file)

    with LogClient("margin_trading", level=args.log_level) as log:
        try:
            with DatabaseFactory.get_connector(config) as db:
                sync_margin_trading(
                    db,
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
            log.exception("margin_trading pipeline 執行失敗", stage="RUN")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
