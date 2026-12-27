"""同步當日主力券商分點進出排行至 market.broker_trading（Yahoo 僅支援當日資料）。

使用方式：
    python -m src.pipelines.broker_trading.update
    python -m src.pipelines.broker_trading.update --symbols 2330 8069
    python -m src.pipelines.broker_trading.update --market twse --only-tradable --dry-run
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
    is_trading_day,
    parse_csv_list,
    today_taipei,
)
from src.providers import YahooClient
from src.storage import DatabaseConnector, DatabaseFactory, PostgreConfig
from src.utils.logging import LogClient

from ._utils import DEFAULT_BROKER_TYPES, transform_broker_rows


def sync_broker_trading(
    db: DatabaseConnector,
    *,
    market: str = "all",
    types: Sequence[str] | None = DEFAULT_BROKER_TYPES,
    symbols: Sequence[str] | None = None,
    only_active: bool = False,
    only_tradable: bool = False,
    batch_size: int = 1000,
    dry_run: bool = False,
    skip_calendar_check: bool = False,
    client: YahooClient | None = None,
    log: LogClient | None = None,
) -> int:
    """逐檔抓取當日主力分點買賣超排行並 upsert 至 market.broker_trading。"""
    if not skip_calendar_check:
        today = today_taipei()
        if not is_trading_day(db, today, log=log):
            if log:
                log.info(
                    "今日為休市日，略過主力分點進出同步",
                    stage="PRECHECK",
                    date=today,
                )
            return 0

    yahoo = client or YahooClient()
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

    if log:
        log.info(
            "開始同步主力分點進出排行",
            stage="EXTRACT",
            target_count=len(targets),
        )

    total_written = 0
    failed_count = 0

    for stock in targets:
        symbol = str(stock["symbol"])
        symbol_id = int(stock["id"])
        try:
            raw_rows = yahoo.get_broker_trading(symbol=symbol)
            if not raw_rows:
                continue
            records = transform_broker_rows(raw_rows, symbol_id)
        except Exception:
            failed_count += 1
            if log:
                log.exception("抓取主力分點排行失敗", stage="EXTRACT", symbol=symbol)
            continue

        if dry_run:
            total_written += len(records)
            continue

        with db.transaction():
            written = db.upsert_many(
                table="broker_trading",
                schema="market",
                records=records,
                conflict_columns=["symbol_id", "date", "side", "broker_name"],
                batch_size=batch_size,
            )
        total_written += written

    if log:
        log.info(
            "主力分點進出排行同步結束",
            stage="LOAD" if not dry_run else "DRY_RUN",
            rows=total_written,
            failed_count=failed_count,
        )

    return total_written


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Sync daily broker trading rankings from Yahoo into market.broker_trading."
    )
    add_market_arg(parser, choices=("all", "twse", "tpex"), default="all")
    add_types_arg(parser, default=DEFAULT_BROKER_TYPES)
    add_symbol_args(parser)
    parser.add_argument(
        "--force",
        action="store_true",
        help="Skip info.trading_calendar holiday pre-check and force execution.",
    )
    add_common_args(parser)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    symbols = parse_csv_list(args.symbols)
    types = parse_csv_list(args.types)
    config = PostgreConfig.from_env(env_file=args.env_file)

    with LogClient("broker_trading", level=args.log_level) as log:
        try:
            with DatabaseFactory.get_connector(config) as db:
                sync_broker_trading(
                    db,
                    market=args.market,
                    types=types,
                    symbols=symbols,
                    only_active=args.only_active,
                    only_tradable=args.only_tradable,
                    batch_size=args.batch_size,
                    dry_run=args.dry_run,
                    skip_calendar_check=args.force,
                    log=log,
                )
        except Exception:
            log.exception("broker_trading pipeline 執行失敗", stage="RUN")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
