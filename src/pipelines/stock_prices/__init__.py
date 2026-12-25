"""個股日成交資訊（OHLCV + 成交金額）同步 Pipeline。"""

from .update import sync_stock_prices

__all__ = ["sync_stock_prices"]
