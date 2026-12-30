"""跨 Pipeline 共用的 argparse CLI 參數工具。"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Sequence

from .dates import today_taipei


def parse_csv_list(raw_values: Sequence[str] | None) -> list[str] | None:
    """將 `--symbols 2330 2317` 或 `--symbols 2330,2317` 統一解析為去重 list[str]。"""
    if not raw_values:
        return None

    items: list[str] = []
    for raw in raw_values:
        for part in str(raw).split(","):
            cleaned = part.strip()
            if cleaned and cleaned not in items:
                items.append(cleaned)
    return items or None


def add_common_args(
    parser: argparse.ArgumentParser,
    *,
    default_batch_size: int = 1000,
) -> None:
    """註冊所有 Pipeline 共用的執行參數。"""
    parser.add_argument(
        "--env-file",
        type=Path,
        default=None,
        help="Optional path to .env file for PostgreConfig.from_env().",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        help="Logging level (default: INFO).",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=default_batch_size,
        help=f"Batch size for database upsert_many (default: {default_batch_size}).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch and transform data without writing to the database.",
    )


def add_market_arg(
    parser: argparse.ArgumentParser,
    *,
    choices: Sequence[str] = ("all", "twse", "tpex"),
    default: str = "all",
) -> None:
    """註冊市場篩選參數 `--market`。"""
    parser.add_argument(
        "--market",
        choices=list(choices),
        default=default,
        help=f"Market filter (default: {default}).",
    )


def add_types_arg(
    parser: argparse.ArgumentParser,
    *,
    default: Sequence[str] = ("stock", "etf"),
) -> None:
    """註冊證券類別篩選參數 `--types`（傳入 `all` 代表不篩選）。"""
    parser.add_argument(
        "--types",
        nargs="+",
        default=list(default),
        help=(
            "Security type filter (e.g. --types stock etf, or --types all). "
            f"Default: {' '.join(default)}."
        ),
    )


def add_symbol_args(parser: argparse.ArgumentParser) -> None:
    """註冊股票代號與狀態篩選參數。"""
    parser.add_argument(
        "--symbols",
        nargs="+",
        default=None,
        help="Optional symbol list (space or comma separated, e.g. --symbols 2330 2317).",
    )
    parser.add_argument(
        "--only-tradable",
        action="store_true",
        help="Only query stocks where info.stocks_list.is_tradable is TRUE.",
    )
    parser.add_argument(
        "--only-active",
        action="store_true",
        help="Only query stocks where info.stocks_list.is_active is TRUE.",
    )


def add_date_args(parser: argparse.ArgumentParser) -> None:
    """註冊單日更新與區間回補共用的日期 CLI 參數。"""
    parser.add_argument(
        "--date",
        default=None,
        help="Single target ISO date YYYY-MM-DD (default: today in Asia/Taipei).",
    )
    parser.add_argument(
        "--start-date",
        default=None,
        help="Start ISO date YYYY-MM-DD for historical backfill mode.",
    )
    parser.add_argument(
        "--end-date",
        default=None,
        help="End ISO date YYYY-MM-DD for historical backfill mode (default: today).",
    )
    parser.add_argument(
        "--skip-existing",
        action="store_true",
        help="Skip dates/months that already have rows in the database (backfill mode).",
    )


def resolve_date_mode(
    *,
    date: str | None,
    start_date: str | None,
    end_date: str | None,
) -> tuple[str, str]:
    """解析 CLI 日期參數並回傳 (start_date, end_date)。

    - 未傳任何日期：回傳 (today, today)。
    - 只傳 --date：回傳 (date, date)。
    - 傳 --start-date（可選 --end-date）：回傳 (start_date, end_date or today)。
    - 同時傳 --date 與區間參數、或只傳 --end-date：拋出 ValueError。
    """
    if date and (start_date or end_date):
        raise ValueError("Cannot combine --date with --start-date or --end-date.")
    if end_date and not start_date:
        raise ValueError("--end-date requires --start-date.")

    today = today_taipei()
    if start_date:
        return start_date, end_date or today

    target = date or today
    return target, target
