"""融資融券與借券賣出日報同步 Pipeline。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .update import sync_margin_trading

__all__ = ["sync_margin_trading"]


def __getattr__(name: str) -> Any:
    """延遲匯入 update 模組，避免 `python -m` 執行時觸發 runpy RuntimeWarning（模組重複載入）。"""
    if name == "sync_margin_trading":
        from .update import sync_margin_trading

        return sync_margin_trading
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
