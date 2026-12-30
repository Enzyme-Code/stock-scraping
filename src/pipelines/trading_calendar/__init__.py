"""市場交易日曆同步 Pipeline。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .update import sync_trading_calendar

__all__ = ["sync_trading_calendar"]


def __getattr__(name: str) -> Any:
    """延遲匯入 update 模組，避免 `python -m` 執行時觸發 runpy RuntimeWarning（模組重複載入）。"""
    if name == "sync_trading_calendar":
        from .update import sync_trading_calendar

        return sync_trading_calendar
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
