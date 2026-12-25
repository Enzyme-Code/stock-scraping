"""跨 Pipeline 共用工具函式。"""

from .cli import (
    add_common_args,
    add_date_args,
    add_market_arg,
    add_symbol_args,
    add_types_arg,
    parse_csv_list,
    resolve_date_mode,
)
from .dates import (
    get_taipei_tz,
    iter_month_starts,
    iter_weekdays,
    today_taipei,
)
from .db import (
    EXCHANGE_CODES,
    MARKET_TO_EXCHANGE,
    attach_symbol_id,
    fetch_existing_dates_by_symbol,
    fetch_existing_market_dates,
    fetch_symbol_id_map,
    fetch_target_stocks,
    normalize_exchange,
    resolve_exchanges,
)

from .translation import to_simplified, to_traditional

__all__ = [
    "EXCHANGE_CODES",
    "MARKET_TO_EXCHANGE",
    "add_common_args",
    "add_date_args",
    "add_market_arg",
    "add_symbol_args",
    "add_types_arg",
    "attach_symbol_id",
    "fetch_existing_dates_by_symbol",
    "fetch_existing_market_dates",
    "fetch_symbol_id_map",
    "fetch_target_stocks",
    "get_taipei_tz",
    "iter_month_starts",
    "iter_weekdays",
    "normalize_exchange",
    "parse_csv_list",
    "resolve_date_mode",
    "resolve_exchanges",
    "to_simplified",
    "to_traditional",
    "today_taipei",
]
