"""同步上市/上櫃/興櫃證券清單至 info.stocks_list。

使用方式：
    python -m src.pipelines.stock_list.update
    python -m src.pipelines.stock_list.update --market twse
    python -m src.pipelines.stock_list.update --types stock etf
    python -m src.pipelines.stock_list.update --types all --dry-run
"""

from __future__ import annotations

import argparse
from typing import Sequence

from src.pipelines.utils import add_common_args, add_market_arg, add_types_arg, parse_csv_list
from src.providers import TwseClient
from src.providers.twse.model import MarketLiteral
from src.storage import DatabaseConnector, DatabaseFactory, PostgreConfig
from src.utils.logging import LogClient

from ._utils import (
    DEFAULT_STOCK_LIST_TYPES,
    STOCK_LIST_UPDATE_COLUMNS,
    transform_security_rows,
)


def sync_stock_list(
    db: DatabaseConnector,
    *,
    market: MarketLiteral = "all",
    types: Sequence[str] | None = DEFAULT_STOCK_LIST_TYPES,
    batch_size: int = 1000,
    dry_run: bool = False,
    client: TwseClient | None = None,
    log: LogClient | None = None,
) -> int:
    """同步 ISIN 清單與繁簡中文名稱，保留其他語系及手動設定的優先序。"""
    twse_client = client or TwseClient()

    if log:
        log.info(
            "開始抓取證券清單",
            stage="EXTRACT",
            market=market,
            types=",".join(types) if types else "all",
        )

    raw_rows = twse_client.get_list(market=market)
    records = transform_security_rows(raw_rows, types=types, default_priority=0)

    if log:
        log.info(
            "證券清單清洗完成",
            stage="TRANSFORM",
            raw_count=len(raw_rows),
            filtered_count=len(records),
        )

    if not records or dry_run:
        if dry_run and log:
            log.info(
                "Dry-run 模式：略過寫入資料庫",
                stage="DRY_RUN",
                count=len(records),
            )
        return len(records)

    with db.transaction():
        written = db.upsert_many(
            table="stocks_list",
            schema="info",
            records=records,
            conflict_columns=["symbol"],
            update_columns=STOCK_LIST_UPDATE_COLUMNS,
            merge_jsonb_columns=("display_name",),
            batch_size=batch_size,
        )

    if log:
        log.info("證券清單寫入完成", stage="LOAD", table="info.stocks_list", rows=written)

    return written


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Sync securities list (ISIN) into info.stocks_list."
    )
    add_market_arg(parser, choices=("all", "twse", "tpex", "esb"), default="all")
    add_types_arg(parser, default=DEFAULT_STOCK_LIST_TYPES)
    add_common_args(parser)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    types = parse_csv_list(args.types)
    config = PostgreConfig.from_env(env_file=args.env_file)

    with LogClient("stock_list", level=args.log_level) as log:
        try:
            with DatabaseFactory.get_connector(config) as db:
                sync_stock_list(
                    db,
                    market=args.market,
                    types=types,
                    batch_size=args.batch_size,
                    dry_run=args.dry_run,
                    log=log,
                )
        except Exception:
            log.exception("stock_list pipeline 執行失敗", stage="RUN")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
