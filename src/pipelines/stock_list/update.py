"""同步上市/上櫃/興櫃證券清單至 info.stocks_list（整合 TWSE ISIN 與 MOPS 英文簡稱）。

使用方式：
    python -m src.pipelines.stock_list.update
    python -m src.pipelines.stock_list.update --market twse
    python -m src.pipelines.stock_list.update --types stock etf
    python -m src.pipelines.stock_list.update --no-english --dry-run
"""

from __future__ import annotations

import argparse
from typing import Sequence

from src.pipelines.utils import add_common_args, add_market_arg, add_types_arg, parse_csv_list
from src.providers import MopsClient, TwseClient
from src.providers.twse.model import MarketLiteral
from src.storage import DatabaseConnector, DatabaseFactory, PostgreConfig
from src.utils.logging import LogClient

from ._utils import (
    DEFAULT_STOCK_LIST_TYPES,
    STOCK_LIST_UPDATE_COLUMNS,
    build_english_name_map,
    transform_security_rows,
)


def _fetch_mops_english_names(
    market: MarketLiteral,
    mops_client: MopsClient,
    log: LogClient | None,
) -> dict[str, str]:
    """從 MOPS 彙總表抓取對應市場（僅上市/上櫃/興櫃，不含公發）的英文簡稱，失敗時降級略過。"""
    markets_to_fetch: tuple[str, ...] = (
        ("twse", "tpex", "esb") if market == "all" else (market,)
    )
    mops_rows: list[dict] = []

    for mkt in markets_to_fetch:
        try:
            mops_rows.extend(mops_client.get_list(market=mkt))  # type: ignore[arg-type]
        except Exception:
            if log:
                log.warning(
                    "抓取 MOPS 英文簡稱失敗，將保留既有多語系並繼續同步主檔",
                    stage="EXTRACT",
                    market=mkt,
                )

    return build_english_name_map(mops_rows)


def sync_stock_list(
    db: DatabaseConnector,
    *,
    market: MarketLiteral = "all",
    types: Sequence[str] | None = DEFAULT_STOCK_LIST_TYPES,
    include_english: bool = True,
    batch_size: int = 1000,
    dry_run: bool = False,
    client: TwseClient | None = None,
    mops_client: MopsClient | None = None,
    log: LogClient | None = None,
) -> int:
    """同步 ISIN 清單與多語系名稱（zh-TW / zh-CN / en），保留其他語系及手動設定的優先序。"""
    twse_client = client or TwseClient()

    if log:
        log.info(
            "開始抓取證券清單",
            stage="EXTRACT",
            market=market,
            types=",".join(types) if types else "all",
            include_english=include_english,
        )

    raw_rows = twse_client.get_list(market=market)

    english_name_map: dict[str, str] = {}
    if include_english:
        english_name_map = _fetch_mops_english_names(
            market=market,
            mops_client=mops_client or MopsClient(),
            log=log,
        )

    records = transform_security_rows(
        raw_rows,
        types=types,
        default_priority=0,
        english_name_map=english_name_map,
    )

    if log:
        log.info(
            "證券清單清洗完成",
            stage="TRANSFORM",
            raw_count=len(raw_rows),
            filtered_count=len(records),
            english_matched=len(english_name_map),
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
        existing_rows = db.execute("SELECT symbol FROM info.stocks_list")
        existing_symbols = {str(row["symbol"]) for row in existing_rows}

        existing_records = [r for r in records if r["symbol"] in existing_symbols]
        new_records = [r for r in records if r["symbol"] not in existing_symbols]

        updated = 0
        inserted = 0
        if existing_records:
            # 既有標的改走 UPDATE，避免 INSERT ... ON CONFLICT 在衝突時空耗 IDENTITY 序號
            updated = db.update_many(
                table="stocks_list",
                schema="info",
                records=existing_records,
                match_columns=["symbol"],
                update_columns=STOCK_LIST_UPDATE_COLUMNS,
                merge_jsonb_columns=("display_name",),
                batch_size=batch_size,
            )
        if new_records:
            inserted = db.upsert_many(
                table="stocks_list",
                schema="info",
                records=new_records,
                conflict_columns=["symbol"],
                update_columns=STOCK_LIST_UPDATE_COLUMNS,
                merge_jsonb_columns=("display_name",),
                batch_size=batch_size,
            )
        written = updated + inserted

    if log:
        log.info(
            "證券清單寫入完成",
            stage="LOAD",
            table="info.stocks_list",
            rows=written,
            updated=updated,
            inserted=inserted,
        )

    return written


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Sync securities list (ISIN + MOPS English abbreviation) into info.stocks_list."
    )
    add_market_arg(parser, choices=("all", "twse", "tpex", "esb"), default="all")
    add_types_arg(parser, default=DEFAULT_STOCK_LIST_TYPES)
    parser.add_argument(
        "--no-english",
        action="store_true",
        help="Skip fetching English abbreviations from MOPS get_list().",
    )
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
                    include_english=not args.no_english,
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
