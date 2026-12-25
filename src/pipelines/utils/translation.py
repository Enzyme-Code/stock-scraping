"""使用 OpenCC 離線轉換臺灣繁體與簡體中文。"""

from functools import cache

from opencc import OpenCC


@cache
def _converter(config: str) -> OpenCC:
    """首次使用時載入對應字典，供後續資料列共用。"""
    return OpenCC(config)


def to_simplified(text: str | None) -> str | None:
    """將臺灣繁體轉為簡體，保留 None 與空字串。"""
    return _converter("tw2s").convert(text) if text else text


def to_traditional(text: str | None) -> str | None:
    """將簡體轉為臺灣繁體，保留 None 與空字串。"""
    return _converter("s2tw").convert(text) if text else text
