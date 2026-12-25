"""stock_list Pipeline 專屬轉換工具。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from psycopg.types.json import Jsonb

from src.pipelines.utils import to_simplified

DEFAULT_STOCK_LIST_TYPES: tuple[str, ...] = ("stock", "etf")

# ON CONFLICT 更新時刻意不包含 priority 與 is_tradable，避免覆蓋未來手動設定的值
STOCK_LIST_UPDATE_COLUMNS: tuple[str, ...] = (
    "display_name",
    "type",
    "isin_code",
    "listing_date",
    "market",
    "industry",
    "cfi_code",
    "is_active",
)


def resolve_type_filter(types: Sequence[str] | None) -> set[str] | None:
    """解析證券類別篩選條件；若包含 'all' 或為空則回傳 None（不過濾）。"""
    if not types:
        return None
    normalized = {t.strip().lower() for t in types if t.strip()}
    if not normalized or "all" in normalized:
        return None
    return normalized


def transform_security_rows(
    rows: Sequence[Mapping[str, Any]],
    *,
    types: Sequence[str] | None = DEFAULT_STOCK_LIST_TYPES,
    default_priority: int = 0,
) -> list[dict[str, Any]]:
    """將 TwseClient.get_list() 結果轉換為符合 info.stocks_list schema 的資料列。"""
    allowed_types = resolve_type_filter(types)
    transformed: list[dict[str, Any]] = []
    seen_symbols: set[str] = set()

    for row in rows:
        symbol = str(row.get("symbol", "")).strip()
        if not symbol or symbol in seen_symbols:
            continue

        sec_type = str(row.get("type", "")).strip()
        if allowed_types is not None and sec_type.lower() not in allowed_types:
            continue

        name = (row.get("name") or "").strip()
        names = {"zh-TW": name, "zh-CN": to_simplified(name)} if name else {}
        seen_symbols.add(symbol)
        transformed.append(
            {
                "symbol": symbol,
                "display_name": Jsonb(names),
                "type": sec_type,
                "isin_code": str(row.get("isin_code", "")).strip(),
                "listing_date": row.get("listing_date"),
                "market": str(row.get("market", "")).strip(),
                "industry": row.get("industry"),
                "cfi_code": str(row.get("cfi_code", "")).strip(),
                "is_active": True,
                "priority": default_priority,
            }
        )

    return transformed
