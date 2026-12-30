"""company_profiles Pipeline 專屬欄位映射與轉換工具。"""

from __future__ import annotations

from typing import Any, Mapping

DEFAULT_COMPANY_TYPES: tuple[str, ...] = ("stock", "innovation_board")

COMPANY_PROFILE_COLUMNS: tuple[str, ...] = (
    "company_name",
    "company_abbreviation",
    "company_english_name",
    "company_english_abbreviation",
    "market_name",
    "industry_category",
    "enterprise_unified_number",
    "establish_date",
    "publish_date",
    "listing_date",
    "otc_date",
    "rotc_date",
    "chairman",
    "president",
    "capital_amount",
    "common_stock_price",
    "common_stock_amount",
    "private_stock_amount",
    "special_stock_amount",
    "common_stock_distribute",
    "report_type",
    "accounting_office",
    "internet_address",
    "address",
    "main_business",
)


def transform_profile_row(
    raw_row: Mapping[str, Any],
    symbol_id: int,
) -> dict[str, Any]:
    """將 MopsClient.get_company_info() 單筆結果轉換為 info.company_profiles 格式。"""
    record: dict[str, Any] = {"symbol_id": symbol_id}
    for col in COMPANY_PROFILE_COLUMNS:
        record[col] = raw_row.get(col)
    return record
