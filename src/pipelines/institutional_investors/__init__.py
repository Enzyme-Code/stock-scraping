"""三大法人買賣超日報同步 Pipeline。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .update import sync_institutional_investors

__all__ = ["sync_institutional_investors"]


def __getattr__(name: str) -> Any:
    """延遲匯入 update 模組，避免 `python -m` 執行時觸發 runpy RuntimeWarning（模組重複載入）。"""
    if name == "sync_institutional_investors":
        from .update import sync_institutional_investors

        return sync_institutional_investors
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
