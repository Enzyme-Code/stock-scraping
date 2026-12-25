"""institutional_investors Pipeline 專屬轉換工具。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

INVESTOR_COLUMNS: tuple[str, ...] = (
    "date",
    "foreign_buy",
    "foreign_sell",
    "foreign_dealer_buy",
    "foreign_dealer_sell",
    "trust_buy",
    "trust_sell",
    "dealer_self_buy",
    "dealer_self_sell",
    "dealer_hedge_buy",
    "dealer_hedge_sell",
)


def transform_investor_rows(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """將已附加 symbol_id 的三大法人明細裁切為 market.institutional_investors 欄位。"""
    records: list[dict[str, Any]] = []
    for row in rows:
        item: dict[str, Any] = {"symbol_id": int(row["symbol_id"])}
        for col in INVESTOR_COLUMNS:
            item[col] = row[col]
        records.append(item)
    return records
