"""同步個股日成交資訊（OHLCV + 成交金額）至 market.stock_prices。

API 以「單檔 + 所屬月份」回傳整月資料；支援透過 CLI 切換單月更新與區間回補：
    python -m src.pipelines.stock_prices.update
    python -m src.pipelines.stock_prices.update --date 2026-12-20 --symbols 2330 6118
    python -m src.pipelines.stock_prices.update --start-date 2026-01-01 --end-date 2026-12-20 --skip-existing
"""

from __future__ import annotations

import argparse
from typing import Sequence

from src.pipelines.utils import (
    add_common_args,
    add_date_args,
    add_market_arg,
    add_symbol_args,
    add_types_arg,
    fetch_existing_dates_by_symbol,
    fetch_target_stocks,
    iter_month_starts,
    parse_csv_list,
    resolve_date_mode,
)
from src.providers import TpexClient, TwseClient
from src.storage import DatabaseConnector, DatabaseFactory, PostgreConfig
from src.utils.logging import LogClient

from ._utils import DEFAULT_PRICE_TYPES, transform_price_rows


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


def sync_stock_prices(
    db: DatabaseConnector,
    *,
    date: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    market: str = "all",
    types: Sequence[str] | None = DEFAULT_PRICE_TYPES,
    symbols: Sequence[str] | None = None,
    only_active: bool = False,
    only_tradable: bool = False,
    skip_existing: bool = False,
    batch_size: int = 1000,
    dry_run: bool = False,
    twse_client: TwseClient | None = None,
    tpex_client: TpexClient | None = None,
    log: LogClient | None = None,
) -> int:
    """抓取指定月份或日期區間的個股日成交資訊並 upsert 至 market.stock_prices。"""
    resolved_start, resolved_end = resolve_date_mode(
        date=date,
        start_date=start_date,
        end_date=end_date,
    )
    month_dates = iter_month_starts(resolved_start, resolved_end)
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

    if log:
        log.info(
            "開始同步個股日成交資訊",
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
            rows=total_written,
            failed_count=failed_count,
        )

    return total_written


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Sync daily stock prices (OHLCV + value) into market.stock_prices."
    )
    add_date_args(parser)
    add_market_arg(parser, choices=("all", "twse", "tpex"), default="all")
    add_types_arg(parser, default=DEFAULT_PRICE_TYPES)
    add_symbol_args(parser)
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
