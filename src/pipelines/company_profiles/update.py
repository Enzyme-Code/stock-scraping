"""同步公開資訊觀測站公司基本資訊至 info.company_profiles（僅針對 stock，排除 ETF）。

使用方式：
    python -m src.pipelines.company_profiles.update
    python -m src.pipelines.company_profiles.update --market twse --only-missing
    python -m src.pipelines.company_profiles.update --symbols 2330 2317 --dry-run
"""

from __future__ import annotations

import argparse
from typing import Sequence

from src.pipelines.utils import (
    add_common_args,
    add_market_arg,
    add_symbol_args,
    add_types_arg,
    fetch_target_stocks,
    parse_csv_list,
)
from src.providers import MopsClient
from src.storage import DatabaseConnector, DatabaseFactory, PostgreConfig
from src.utils.logging import LogClient

from ._utils import DEFAULT_COMPANY_TYPES, transform_profile_row


def _fetch_existing_profile_ids(db: DatabaseConnector) -> set[int]:
    rows = db.execute("SELECT symbol_id FROM info.company_profiles")
    return {int(row["symbol_id"]) for row in rows}


def sync_company_profiles(
    db: DatabaseConnector,
    *,
    market: str = "all",
    types: Sequence[str] | None = DEFAULT_COMPANY_TYPES,
    symbols: Sequence[str] | None = None,
    only_missing: bool = False,
    only_active: bool = False,
    only_tradable: bool = False,
    batch_size: int = 200,
    dry_run: bool = False,
    client: MopsClient | None = None,
    log: LogClient | None = None,
) -> int:
    """逐檔抓取公司基本資訊並 upsert 至 info.company_profiles（預設涵蓋 stock 與 innovation_board）。"""
    mops_client = client or MopsClient()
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

    if only_missing:
        existing_ids = _fetch_existing_profile_ids(db)
        targets = [row for row in targets if int(row["id"]) not in existing_ids]

    if log:
        log.info(
            "開始同步公司基本資訊",
            stage="EXTRACT",
            target_count=len(targets),
            only_missing=only_missing,
        )

    if not targets:
        return 0

    records: list[dict] = []
    written_count = 0
    failed_count = 0

    for idx, stock in enumerate(targets, start=1):
        symbol = str(stock["symbol"])
        symbol_id = int(stock["id"])
        try:
            rows = mops_client.get_company_info(symbol=symbol)
            if not rows:
                if log:
                    log.warning("MOPS 無公司基本資訊，略過", stage="EXTRACT", symbol=symbol)
                continue
            records.append(transform_profile_row(rows[0], symbol_id))
        except Exception:
            failed_count += 1
            if log:
                log.exception("抓取公司基本資訊失敗", stage="EXTRACT", symbol=symbol)
            continue

        if not dry_run and len(records) >= batch_size:
            with db.transaction():
                written_count += db.upsert_many(
                    table="company_profiles",
                    schema="info",
                    records=records,
                    conflict_columns=["symbol_id"],
                    batch_size=batch_size,
                )
            if log:
                log.info(
                    "批次寫入公司基本資訊完成",
                    stage="LOAD",
                    progress=f"{idx}/{len(targets)}",
                    batch_rows=len(records),
                )
            records.clear()

    if records and not dry_run:
        with db.transaction():
            written_count += db.upsert_many(
                table="company_profiles",
                schema="info",
                records=records,
                conflict_columns=["symbol_id"],
                batch_size=batch_size,
            )
    elif dry_run:
        written_count = len(records)

    if log:
        log.info(
            "公司基本資訊同步結束",
            stage="LOAD" if not dry_run else "DRY_RUN",
            rows=written_count,
            failed_count=failed_count,
        )

    return written_count


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Sync company profiles from MOPS into info.company_profiles (stocks only)."
    )
    add_market_arg(parser, choices=("all", "twse", "tpex", "esb"), default="all")
    add_types_arg(parser, default=DEFAULT_COMPANY_TYPES)
    add_symbol_args(parser)
    parser.add_argument(
        "--only-missing",
        action="store_true",
        help="Only fetch companies that do not yet exist in info.company_profiles.",
    )
    add_common_args(parser, default_batch_size=200)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    symbols = parse_csv_list(args.symbols)
    types = parse_csv_list(args.types)
    config = PostgreConfig.from_env(env_file=args.env_file)

    with LogClient("company_profiles", level=args.log_level) as log:
        try:
            with DatabaseFactory.get_connector(config) as db:
                sync_company_profiles(
                    db,
                    market=args.market,
                    types=types,
                    symbols=symbols,
                    only_missing=args.only_missing,
                    only_active=args.only_active,
                    only_tradable=args.only_tradable,
                    batch_size=args.batch_size,
                    dry_run=args.dry_run,
                    log=log,
                )
        except Exception:
            log.exception("company_profiles pipeline 執行失敗", stage="RUN")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
