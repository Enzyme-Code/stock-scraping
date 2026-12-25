"""融資融券與借券賣出日報同步 Pipeline。"""

from .update import sync_margin_trading

__all__ = ["sync_margin_trading"]
