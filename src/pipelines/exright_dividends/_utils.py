"""exright_dividends Pipeline 專屬轉換工具。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

ANNOUNCEMENT_COLUMNS: tuple[str, ...] = (
    "date",
    "ex_type",
    "stock_dividend_ratio",
    "cash_increase_ratio",
    "subscription_price",
    "cash_dividend",
)

RESULT_COLUMNS: tuple[str, ...] = (
    "date",
    "ex_type",
    "before_close",
    "reference_price",
    "right_and_dividend_value",
    "limit_up",
    "limit_down",
    "opening_reference_price",
    "ex_dividend_reference_price",
)


def transform_announcement_rows(
    rows: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """將已附加 symbol_id 的除權除息預告明細轉換為 fundamental.exright_announcements 格式。"""
    records: list[dict[str, Any]] = []
    for row in rows:
        item: dict[str, Any] = {"symbol_id": int(row["symbol_id"])}
        for col in ANNOUNCEMENT_COLUMNS:
            item[col] = row.get(col)
        records.append(item)
    return records


def transform_result_rows(
    rows: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """將已附加 symbol_id 的除權除息結果明細轉換為 fundamental.exright_results 格式。"""
    records: list[dict[str, Any]] = []
    for row in rows:
        item: dict[str, Any] = {"symbol_id": int(row["symbol_id"])}
        for col in RESULT_COLUMNS:
            item[col] = row[col]
        records.append(item)
    return records
