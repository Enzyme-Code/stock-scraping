"""主力券商分點進出排行同步 Pipeline。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .update import sync_broker_trading

__all__ = ["sync_broker_trading"]


def __getattr__(name: str) -> Any:
    """延遲匯入 update 模組，避免 `python -m` 執行時觸發 runpy RuntimeWarning（模組重複載入）。"""
    if name == "sync_broker_trading":
        from .update import sync_broker_trading

        return sync_broker_trading
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
