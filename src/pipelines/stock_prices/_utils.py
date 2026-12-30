"""stock_prices Pipeline 專屬轉換工具。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

DEFAULT_PRICE_TYPES: tuple[str, ...] = ("stock", "etf", "innovation_board")

PRICE_COLUMNS: tuple[str, ...] = (
    "date",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "value",
)


def transform_price_rows(
    rows: Sequence[Mapping[str, Any]],
    symbol_id: int,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
) -> list[dict[str, Any]]:
    """將 TWSE/TPEx get_stock_price 結果轉換為 market.stock_prices 格式（保留 OHLCV + value）。"""
    records: list[dict[str, Any]] = []
    for row in rows:
        row_date = row.get("date")
        if not row_date:
            continue
        date_str = str(row_date)
        if start_date and date_str < start_date:
            continue
        if end_date and date_str > end_date:
            continue

        item: dict[str, Any] = {"symbol_id": symbol_id}
        for col in PRICE_COLUMNS:
            item[col] = row.get(col)
        records.append(item)
    return records


def transform_daily_price_rows(
    rows: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """將已補上 symbol_id 的全市場日行情資料轉換為 market.stock_prices 格式（保留 OHLCV + value）。"""
    records: list[dict[str, Any]] = []
    for row in rows:
        if row.get("symbol_id") is None or not row.get("date"):
            continue
        item: dict[str, Any] = {"symbol_id": int(row["symbol_id"])}
        for col in PRICE_COLUMNS:
            item[col] = row.get(col)
        records.append(item)
    return records
