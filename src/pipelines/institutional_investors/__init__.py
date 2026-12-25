"""三大法人買賣超日報同步 Pipeline。"""

from .update import sync_institutional_investors

__all__ = ["sync_institutional_investors"]
