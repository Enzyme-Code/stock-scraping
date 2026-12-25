"""broker_trading Pipeline 專屬轉換工具。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

DEFAULT_BROKER_TYPES: tuple[str, ...] = ("stock", "etf")


def transform_broker_rows(
    rows: Sequence[Mapping[str, Any]],
    symbol_id: int,
) -> list[dict[str, Any]]:
    """將 YahooClient.get_broker_trading() 結果轉換為 market.broker_trading 格式。"""
    records: list[dict[str, Any]] = []
    for row in rows:
        records.append(
            {
                "symbol_id": symbol_id,
                "date": row["date"],
                "side": row["side"],
                "rank": row["rank"],
                "broker_name": row["broker_name"],
                "buy_volume": row["buy_volume"],
                "sell_volume": row["sell_volume"],
                "avg_price": row.get("avg_price"),
            }
        )
    return records
