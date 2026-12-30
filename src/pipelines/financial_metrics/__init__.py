"""季度財務指標與累計 EPS 同步 Pipeline。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .update import sync_financial_metrics

__all__ = ["sync_financial_metrics"]


def __getattr__(name: str) -> Any:
    """延遲匯入 update 模組，避免 `python -m` 執行時觸發 runpy RuntimeWarning（模組重複載入）。"""
    if name == "sync_financial_metrics":
        from .update import sync_financial_metrics

        return sync_financial_metrics
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
