"""主力券商分點進出排行同步 Pipeline。"""

from .update import sync_broker_trading

__all__ = ["sync_broker_trading"]
