"""同步歷季財務指標（預設全部 34 項 + CUMULATIVE_EPS）至 fundamental.financial_metrics。

MopsFinClient 單次呼叫即回傳自 2013Q1 至今的全部歷季資料，一支 update.py 同時涵蓋初始化與季報更新：
    python -m src.pipelines.financial_metrics.update
    python -m src.pipelines.financial_metrics.update --symbols 2330 2317 --metrics EPS NAV
    python -m src.pipelines.financial_metrics.update --market twse --no-cumulative-eps --dry-run
"""

from __future__ import annotations

import argparse
from typing import Sequence

from src.pipelines.utils import (
    add_common_args,
    add_market_arg,
    add_symbol_args,
    add_types_arg,
    attach_symbol_id,
    fetch_target_stocks,
    parse_csv_list,
)
from src.providers import MopsFinClient
from src.storage import DatabaseConnector, DatabaseFactory, PostgreConfig
from src.utils.logging import LogClient

from ._utils import (
    DEFAULT_CHUNK_SIZE,
    DEFAULT_FINANCIAL_TYPES,
    chunk_symbols,
    compute_cumulative_eps,
    resolve_metrics,
    transform_metric_rows,
)


def sync_financial_metrics(
    db: DatabaseConnector,
    *,
    market: str = "all",
    types: Sequence[str] | None = DEFAULT_FINANCIAL_TYPES,
    symbols: Sequence[str] | None = None,
    metrics: Sequence[str] | None = None,
    include_cumulative_eps: bool = True,
    only_active: bool = False,
    only_tradable: bool = False,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    batch_size: int = 1000,
    dry_run: bool = False,
    client: MopsFinClient | None = None,
    log: LogClient | None = None,
) -> int:
    """批次抓取個股全部 34 項（或指定）財務指標，並可自動計算寫入 CUMULATIVE_EPS。"""
    target_metrics = resolve_metrics(metrics)
    mops_fin = client or MopsFinClient()

    # 財報指標預設涵蓋一般股票 (stock) 與創新板 (innovation_board)，排除 ETF / 權證等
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
    if not targets:
        if log:
            log.warning("查無符合條件的股票清單，略過財務指標同步", stage="EXTRACT")
        return 0

    symbol_id_map = {str(row["symbol"]): int(row["id"]) for row in targets}
    symbol_batches = chunk_symbols([str(row["symbol"]) for row in targets], chunk_size)

    if log:
        log.info(
            "開始同步季度財務指標",
            stage="EXTRACT",
            symbol_count=len(targets),
            metric_count=len(target_metrics),
            chunk_count=len(symbol_batches),
            include_cumulative_eps=include_cumulative_eps,
        )

    total_written = 0
    failed_count = 0

    for metric in target_metrics:
        metric_records: list[dict] = []
        for sym_batch in symbol_batches:
            try:
                raw_rows = mops_fin.get_dataset(symbols=sym_batch, compare_item=metric)  # type: ignore[arg-type]
                if not raw_rows:
                    continue
                matched, _ = attach_symbol_id(raw_rows, symbol_id_map, log=log, stage="TRANSFORM")
                metric_records.extend(transform_metric_rows(matched, metric=metric))
            except Exception:
                failed_count += 1
                if log:
                    log.exception(
                        "抓取財務指標失敗",
                        stage="EXTRACT",
                        metric=metric,
                        symbols=",".join(sym_batch),
                    )

        if metric == "EPS" and include_cumulative_eps and metric_records:
            cum_rows = compute_cumulative_eps(metric_records)
            metric_records.extend(cum_rows)
            if log:
                log.info(
                    "完成累計 EPS (CUMULATIVE_EPS) 計算",
                    stage="TRANSFORM",
                    rows=len(cum_rows),
                )

        if not metric_records:
            continue

        if dry_run:
            total_written += len(metric_records)
            continue

        with db.transaction():
            written = db.upsert_many(
                table="financial_metrics",
                schema="fundamental",
                records=metric_records,
                conflict_columns=["symbol_id", "date", "metric"],
                batch_size=batch_size,
            )
        total_written += written

        if log:
            log.info(
                "財務指標寫入完成",
                stage="LOAD",
                metric=metric,
                rows=written,
            )

    if log:
        log.info(
            "季度財務指標同步結束",
            stage="LOAD" if not dry_run else "DRY_RUN",
            rows=total_written,
            failed_count=failed_count,
        )

    return total_written


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Sync quarterly financial metrics (default: all 34 metrics + CUMULATIVE_EPS) "
            "into fundamental.financial_metrics."
        )
    )
    add_market_arg(parser, choices=("all", "twse", "tpex", "esb"), default="all")
    add_types_arg(parser, default=DEFAULT_FINANCIAL_TYPES)
    add_symbol_args(parser)
    parser.add_argument(
        "--metrics",
        nargs="+",
        default=None,
        help="Metric names to fetch (default: all 34 VALID_COMPARE_ITEMS).",
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=DEFAULT_CHUNK_SIZE,
        help=f"Number of symbols per mopsfin API request (default: {DEFAULT_CHUNK_SIZE}).",
    )
    parser.add_argument(
        "--no-cumulative-eps",
        action="store_true",
        help="Disable automatic CUMULATIVE_EPS calculation from quarterly EPS.",
    )
    add_common_args(parser)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    symbols = parse_csv_list(args.symbols)
    types = parse_csv_list(args.types)
    metrics = parse_csv_list(args.metrics)
    config = PostgreConfig.from_env(env_file=args.env_file)

    with LogClient("financial_metrics", level=args.log_level) as log:
        try:
            with DatabaseFactory.get_connector(config) as db:
                sync_financial_metrics(
                    db,
                    market=args.market,
                    types=types,
                    symbols=symbols,
                    metrics=metrics,
                    include_cumulative_eps=not args.no_cumulative_eps,
                    only_active=args.only_active,
                    only_tradable=args.only_tradable,
                    chunk_size=args.chunk_size,
                    batch_size=args.batch_size,
                    dry_run=args.dry_run,
                    log=log,
                )
        except Exception:
            log.exception("financial_metrics pipeline 執行失敗", stage="RUN")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
