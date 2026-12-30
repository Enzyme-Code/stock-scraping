"""公司基本資訊同步 Pipeline。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .update import sync_company_profiles

__all__ = ["sync_company_profiles"]


def __getattr__(name: str) -> Any:
    """延遲匯入 update 模組，避免 `python -m` 執行時觸發 runpy RuntimeWarning（模組重複載入）。"""
    if name == "sync_company_profiles":
        from .update import sync_company_profiles

        return sync_company_profiles
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
