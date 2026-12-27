"""market_indices Pipeline 專屬轉換工具。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from psycopg.types.json import Jsonb

from src.pipelines.utils import to_simplified

IndexKey = tuple[str, str, str, str]

INDEX_MASTER_CONFLICT_COLUMNS: tuple[str, ...] = (
    "exchange",
    "index_type",
    "category",
    "name",
)

INDEX_MASTER_UPDATE_COLUMNS: tuple[str, ...] = (
    "display_name",
    "is_active",
)

STATISTICS_COLUMNS: tuple[str, ...] = (
    "exchange",
    "date",
    "total_value",
    "total_volume",
    "total_transactions",
    "stock_value",
    "stock_volume",
    "stock_transactions",
    "listed_count",
    "total_capital",
    "total_market_cap",
    "up_count",
    "limit_up_count",
    "down_count",
    "limit_down_count",
    "unchanged_count",
    "untraded_count",
    "no_comparison_count",
    "market_up_count",
    "market_limit_up_count",
    "market_down_count",
    "market_limit_down_count",
    "market_unchanged_count",
    "market_untraded_count",
    "market_no_comparison_count",
)


def make_index_key(row: Mapping[str, Any]) -> IndexKey:
    """從指數資料列提取 (exchange, index_type, category, name) 唯一鍵。"""
    return (
        str(row.get("exchange", "")).strip().upper(),
        str(row.get("index_type", "")).strip().lower(),
        str(row.get("category", "")).strip().upper(),
        str(row.get("name", "")).strip(),
    )


def build_index_master_records(
    rows: Sequence[Mapping[str, Any]],
    existing_keys: set[IndexKey] | None = None,
) -> list[dict[str, Any]]:
    """將新出現的指數整理為 info.market_indices upsert 格式（附 zh-TW / zh-CN 多語系）。"""
    seen: set[IndexKey] = set(existing_keys or ())
    records: list[dict[str, Any]] = []

    for row in rows:
        key = make_index_key(row)
        exchange, index_type, category, name = key
        if not all(key) or key in seen:
            continue
        seen.add(key)

        zh_cn = to_simplified(name) or name
        records.append(
            {
                "exchange": exchange,
                "index_type": index_type,
                "category": category,
                "name": name,
                "display_name": Jsonb({"zh-TW": name, "zh-CN": zh_cn}),
                "is_active": True,
            }
        )
    return records


def split_index_price_records(
    rows: Sequence[Mapping[str, Any]],
    index_id_map: Mapping[IndexKey, int],
    *,
    start_date: str | None = None,
    end_date: str | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """
    將指數行情拆分為兩組 market.index_prices 寫入紀錄：
    - ohlc_records：含開高低收（MI_5MINS_HIST / TPEx sectinx），更新 open/high/low/close。
    - close_only_records：僅收盤指數（TWSE MI_INDEX），僅更新 close 以免覆蓋既有 OHLC。
    """
    ohlc_map: dict[tuple[int, str], dict[str, Any]] = {}
    close_only_map: dict[tuple[int, str], dict[str, Any]] = {}

    for row in rows:
        row_date = row.get("date")
        close_val = row.get("close")
        if not row_date or close_val is None:
            continue
        date_str = str(row_date)
        if start_date and date_str < start_date:
            continue
        if end_date and date_str > end_date:
            continue

        index_id = index_id_map.get(make_index_key(row))
        if index_id is None:
            continue

        pk = (index_id, date_str)
        has_ohlc = any(row.get(k) is not None for k in ("open", "high", "low"))
        record = {
            "index_id": index_id,
            "date": date_str,
            "open": row.get("open"),
            "high": row.get("high"),
            "low": row.get("low"),
            "close": close_val,
        }
        if has_ohlc:
            ohlc_map[pk] = record
            close_only_map.pop(pk, None)
        elif pk not in ohlc_map:
            close_only_map[pk] = record

    return list(ohlc_map.values()), list(close_only_map.values())


def transform_statistics_rows(
    rows: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """將大盤統計與漲跌家數資料列轉換為 market.market_statistics 格式。"""
    records: list[dict[str, Any]] = []
    for row in rows:
        if not row.get("exchange") or not row.get("date"):
            continue
        item: dict[str, Any] = {}
        for col in STATISTICS_COLUMNS:
            item[col] = row.get(col)
        records.append(item)
    return records
