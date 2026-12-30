"""除權除息預告與計算結果同步 Pipeline。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .update import sync_exright_dividends

__all__ = ["sync_exright_dividends"]


def __getattr__(name: str) -> Any:
    """延遲匯入 update 模組，避免 `python -m` 執行時觸發 runpy RuntimeWarning（模組重複載入）。"""
    if name == "sync_exright_dividends":
        from .update import sync_exright_dividends

        return sync_exright_dividends
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
