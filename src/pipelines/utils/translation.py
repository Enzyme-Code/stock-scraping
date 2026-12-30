"""使用 OpenCC 離線轉換臺灣繁體與簡體中文。"""

from __future__ import annotations

from functools import cache
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from opencc import OpenCC


@cache
def _converter(config: str) -> OpenCC:
    """首次使用時才匯入 OpenCC 並載入對應字典（避免不需翻譯的 Pipeline 啟動時多餘載入）。"""
    from opencc import OpenCC

    return OpenCC(config)


def to_simplified(text: str | None) -> str | None:
    """將臺灣繁體轉為簡體，保留 None 與空字串。"""
    return _converter("tw2s").convert(text) if text else text


def to_traditional(text: str | None) -> str | None:
    """將簡體轉為臺灣繁體，保留 None 與空字串。"""
    return _converter("s2tw").convert(text) if text else text
