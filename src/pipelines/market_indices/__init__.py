"""市場指數與大盤統計同步 Pipeline。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .update import sync_market_indices

__all__ = ["sync_market_indices"]


def __getattr__(name: str) -> Any:
    """延遲匯入 update 模組，避免 `python -m` 執行時觸發 runpy RuntimeWarning（模組重複載入）。"""
    if name == "sync_market_indices":
        from .update import sync_market_indices

        return sync_market_indices
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
