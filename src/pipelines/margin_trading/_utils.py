"""margin_trading Pipeline 專屬轉換工具。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

MARGIN_COLUMNS: tuple[str, ...] = (
    "date",
    "margin_buy",
    "margin_sell",
    "margin_cash_repay",
    "margin_prev_balance",
    "margin_balance",
    "margin_limit",
    "short_buy",
    "short_sell",
    "short_stock_repay",
    "short_prev_balance",
    "short_balance",
    "short_limit",
    "offset",
    "sbl_prev_balance",
    "sbl_sell",
    "sbl_repay",
    "sbl_adjust",
    "sbl_balance",
    "sbl_limit",
)


def transform_margin_rows(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """將已附加 symbol_id 的融資融券明細裁切為 market.margin_trading 欄位。"""
    records: list[dict[str, Any]] = []
    for row in rows:
        item: dict[str, Any] = {"symbol_id": int(row["symbol_id"])}
        for col in MARGIN_COLUMNS:
            item[col] = row[col]
        records.append(item)
    return records
