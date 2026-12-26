"""同步除權除息預告表與計算結果表至 fundamental Schema。

支援透過 CLI 切換更新目標（all / announcements / results）與單日／區間回補：
    python -m src.pipelines.exright_dividends.update
    python -m src.pipelines.exright_dividends.update --target announcements
    python -m src.pipelines.exright_dividends.update --start-date 2026-01-01 --end-date 2026-12-20
"""

from __future__ import annotations

import argparse
from typing import Literal, Sequence

from src.pipelines.utils import (
    add_common_args,
    add_date_args,
    add_market_arg,
    attach_symbol_id,
    fetch_symbol_id_map,
    is_trading_day,
    resolve_date_mode,
)
from src.providers import TpexClient, TwseClient
from src.storage import DatabaseConnector, DatabaseFactory, PostgreConfig
from src.utils.logging import LogClient

from ._utils import transform_announcement_rows, transform_result_rows

TargetLiteral = Literal["all", "announcements", "results"]


def _sync_announcements(
    db: DatabaseConnector,
    *,
    markets_to_fetch: Sequence[str],
    symbol_id_map: dict[str, int],
    twse: TwseClient,
    tpex: TpexClient,
    batch_size: int,
    dry_run: bool,
    log: LogClient | None,
) -> tuple[int, int]:
    raw_rows: list[dict] = []
    failed = 0

    for mkt in markets_to_fetch:
        try:
            rows = (
                twse.get_exright_announcements()
                if mkt == "twse"
                else tpex.get_exright_announcements()
            )
            raw_rows.extend(rows)
        except Exception:
            failed += 1
            if log:
                log.exception("抓取除權除息預告表失敗", stage="EXTRACT", market=mkt)

    if not raw_rows:
        return 0, failed

    matched, _ = attach_symbol_id(raw_rows, symbol_id_map, log=log, stage="TRANSFORM")
    records = transform_announcement_rows(matched)
    if not records:
        return 0, failed

    if dry_run:
        return len(records), failed

    with db.transaction():
        written = db.upsert_many(
            table="exright_announcements",
            schema="fundamental",
            records=records,
            conflict_columns=["symbol_id", "date", "ex_type"],
            batch_size=batch_size,
        )

    if log:
        log.info("除權除息預告表寫入完成", stage="LOAD", rows=written)

    return written, failed


def _sync_results(
    db: DatabaseConnector,
    *,
    markets_to_fetch: Sequence[str],
    symbol_id_map: dict[str, int],
    start_date: str,
    end_date: str,
    twse: TwseClient,
    tpex: TpexClient,
    batch_size: int,
    dry_run: bool,
    log: LogClient | None,
) -> tuple[int, int]:
    raw_rows: list[dict] = []
    failed = 0

    for mkt in markets_to_fetch:
        try:
            rows = (
                twse.get_stock_dividend(start_date=start_date, end_date=end_date)
                if mkt == "twse"
                else tpex.get_stock_dividend(start_date=start_date, end_date=end_date)
            )
            raw_rows.extend(rows)
        except Exception:
            failed += 1
            if log:
                log.exception(
                    "抓取除權除息計算結果表失敗",
                    stage="EXTRACT",
                    market=mkt,
                    start_date=start_date,
                    end_date=end_date,
                )

    if not raw_rows:
        return 0, failed

    matched, _ = attach_symbol_id(raw_rows, symbol_id_map, log=log, stage="TRANSFORM")
    records = transform_result_rows(matched)
    if not records:
        return 0, failed

    if dry_run:
        return len(records), failed

    with db.transaction():
        written = db.upsert_many(
            table="exright_results",
            schema="fundamental",
            records=records,
            conflict_columns=["symbol_id", "date", "ex_type"],
            batch_size=batch_size,
        )

    if log:
        log.info(
            "除權除息計算結果表寫入完成",
            stage="LOAD",
            start_date=start_date,
            end_date=end_date,
            rows=written,
        )

    return written, failed


def sync_exright_dividends(
    db: DatabaseConnector,
    *,
    target: TargetLiteral = "all",
    date: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    market: str = "all",
    batch_size: int = 1000,
    dry_run: bool = False,
    twse_client: TwseClient | None = None,
    tpex_client: TpexClient | None = None,
    log: LogClient | None = None,
) -> dict[str, int]:
    """同步除權除息預告表與／或計算結果表。"""
    resolved_start, resolved_end = resolve_date_mode(
        date=date,
        start_date=start_date,
        end_date=end_date,
    )
    is_range_mode = start_date is not None
    summary = {"announcements": 0, "results": 0}

    if not is_range_mode and target != "announcements":
        if not is_trading_day(db, resolved_start, log=log):
            if log:
                log.info(
                    "指定日期為休市日，略過除權息同步",
                    stage="PRECHECK",
                    date=resolved_start,
                )
            return summary

    markets_to_fetch = ("twse", "tpex") if market == "all" else (market,)
    symbol_id_map = fetch_symbol_id_map(db, market=market)

    twse = twse_client or TwseClient()
    tpex = tpex_client or TpexClient()

    failed_count = 0

    run_announcements = target == "announcements" or (
        target == "all" and not is_range_mode
    )
    run_results = target in ("all", "results")

    if run_announcements:
        written, failed = _sync_announcements(
            db,
            markets_to_fetch=markets_to_fetch,
            symbol_id_map=symbol_id_map,
            twse=twse,
            tpex=tpex,
            batch_size=batch_size,
            dry_run=dry_run,
            log=log,
        )
        summary["announcements"] = written
        failed_count += failed

    if run_results:
        written, failed = _sync_results(
            db,
            markets_to_fetch=markets_to_fetch,
            symbol_id_map=symbol_id_map,
            start_date=resolved_start,
            end_date=resolved_end,
            twse=twse,
            tpex=tpex,
            batch_size=batch_size,
            dry_run=dry_run,
            log=log,
        )
        summary["results"] = written
        failed_count += failed

    if log:
        log.info(
            "除權除息同步結束",
            stage="LOAD" if not dry_run else "DRY_RUN",
            announcements=summary["announcements"],
            results=summary["results"],
            failed_count=failed_count,
        )

    return summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Sync ex-right/dividend announcements and results into "
            "fundamental.exright_announcements and fundamental.exright_results."
        )
    )
    parser.add_argument(
        "--target",
        choices=("all", "announcements", "results"),
        default="all",
        help="Which table(s) to sync (default: all; range mode defaults to results).",
    )
    add_date_args(parser)
    add_market_arg(parser, choices=("all", "twse", "tpex"), default="all")
    add_common_args(parser)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = PostgreConfig.from_env(env_file=args.env_file)

    with LogClient("exright_dividends", level=args.log_level) as log:
        try:
            with DatabaseFactory.get_connector(config) as db:
                sync_exright_dividends(
                    db,
                    target=args.target,
                    date=args.date,
                    start_date=args.start_date,
                    end_date=args.end_date,
                    market=args.market,
                    batch_size=args.batch_size,
                    dry_run=args.dry_run,
                    log=log,
                )
        except Exception:
            log.exception("exright_dividends pipeline 執行失敗", stage="RUN")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
