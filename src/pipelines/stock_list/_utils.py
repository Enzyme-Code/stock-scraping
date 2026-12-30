"""stock_list Pipeline 專屬轉換工具。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from psycopg.types.json import Jsonb

from src.pipelines.utils import normalize_exchange, to_simplified

DEFAULT_STOCK_LIST_TYPES: tuple[str, ...] = ("stock", "etf", "innovation_board")

# 寫入 info.stocks_list 時將特定 ISIN 子類別歸類為統一商品類別（臺灣創新板歸類為一般股票 stock）
STOCK_TYPE_NORMALIZATION: dict[str, str] = {
    "innovation_board": "stock",
}

# ON CONFLICT 更新時刻意不包含 priority 與 is_tradable，避免覆蓋未來手動設定的值
STOCK_LIST_UPDATE_COLUMNS: tuple[str, ...] = (
    "display_name",
    "type",
    "isin_code",
    "listing_date",
    "exchange",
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


def build_english_name_map(
    mops_rows: Sequence[Mapping[str, Any]],
) -> dict[str, str]:
    """將 MopsClient.get_list() 結果整理為 {symbol: company_english_abbreviation} 對照表。"""
    mapping: dict[str, str] = {}
    for row in mops_rows:
        symbol = str(row.get("symbol") or "").strip()
        en_name = str(row.get("company_english_abbreviation") or "").strip()
        if symbol and en_name:
            mapping[symbol] = en_name
    return mapping


def transform_security_rows(
    rows: Sequence[Mapping[str, Any]],
    *,
    types: Sequence[str] | None = DEFAULT_STOCK_LIST_TYPES,
    default_priority: int = 0,
    english_name_map: Mapping[str, str] | None = None,
) -> list[dict[str, Any]]:
    """將 TwseClient.get_list() 與選配 MOPS 英文簡稱轉換為符合 info.stocks_list schema 的資料列。"""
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
        stored_type = STOCK_TYPE_NORMALIZATION.get(sec_type.lower(), sec_type)

        name = (row.get("name") or "").strip()
        names: dict[str, str] = {}
        if name:
            names["zh-TW"] = name
            simplified = to_simplified(name)
            if simplified:
                names["zh-CN"] = simplified
        if english_name_map:
            en_name = (english_name_map.get(symbol) or "").strip()
            if en_name:
                names["en"] = en_name

        seen_symbols.add(symbol)
        transformed.append(
            {
                "symbol": symbol,
                "display_name": Jsonb(names),
                "type": stored_type,
                "isin_code": str(row.get("isin_code", "")).strip(),
                "listing_date": row.get("listing_date"),
                "exchange": normalize_exchange(str(row.get("market", ""))),
                "industry": row.get("industry"),
                "cfi_code": str(row.get("cfi_code", "")).strip(),
                "is_active": True,
                "priority": default_priority,
            }
        )

    return transformed
