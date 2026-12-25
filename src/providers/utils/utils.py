from datetime import datetime
import re
from typing import Any, Dict, List, Optional, Tuple, Union

from ..handler.model import MarginTradingItem


def clean_text(text: Optional[str]) -> str:
    """清除字串前後的半形與全形空白 (\u3000)。"""
    if not text:
        return ""
    return text.replace("\u3000", " ").strip()


def split_symbol_name(raw_text: str) -> Tuple[str, str]:
    """
    將「代號　名稱」(例如 '1101　台泥' 或 '0050  元大台灣50') 拆分為 (symbol, name)。
    支援全形空白 (\u3000) 與一般空白分隔。
    """
    cleaned = raw_text.strip()
    parts = re.split(r"[\u3000\s]+", cleaned, maxsplit=1)
    if len(parts) == 2:
        return parts[0].strip(), parts[1].strip()
    return cleaned, ""


def to_iso_date(date_str: Optional[str]) -> Optional[str]:
    """
    將常見日期字串轉換為 ISO 格式 (YYYY-MM-DD)。
    支援：
    - 西元斜線/橫線/無分隔：'1962/02/09', '1962-02-09', '19620209'
    - 民國年斜線/橫線：'113/02/09', '113-02-09'
    - 西元季度格式：'2026Q1' -> '2026-01-01', '2026Q2' -> '2026-04-01', '2026Q3' -> '2026-07-01', '2026Q4' -> '2026-10-01'
    若無法解析或為空字串則回傳 None。
    """
    cleaned = clean_text(date_str)
    if not cleaned:
        return None

    # 1. 嘗試西元季度格式 (例如 2026Q1 ~ 2026Q4，統一轉為該季第一天 01/04/07/10-01)
    quarter_match = re.match(r"^(\d{4})[Qq]([1-4])$", cleaned)
    if quarter_match:
        year = quarter_match.group(1)
        q_num = quarter_match.group(2)
        quarter_start_map = {
            "1": "01-01",
            "2": "04-01",
            "3": "07-01",
            "4": "10-01",
        }
        return f"{year}-{quarter_start_map[q_num]}"

    # 2. 嘗試標準西元格式
    for fmt in ("%Y/%m/%d", "%Y-%m-%d", "%Y%m%d", "%Y.%m.%d"):
        try:
            return datetime.strptime(cleaned, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue

    # 3. 嘗試民國年或中文年月日格式 (例如 113/02/09、98-05-01、115年12月02日、84/12/26*)
    roc_match = re.match(
        r"^(\d{1,4})(?:[/\-.]|年)(\d{1,2})(?:[/\-.]|月)(\d{1,2})日?\*?$", cleaned
    )
    if roc_match:
        raw_year = int(roc_match.group(1))
        year = raw_year + 1911 if raw_year < 1911 else raw_year
        month = int(roc_match.group(2))
        day = int(roc_match.group(3))
        try:
            return datetime(year, month, day).strftime("%Y-%m-%d")
        except ValueError:
            return None

    return None


def format_iso_date(date_str: str, output_format: str) -> str:
    """
    強制驗證傳入的 date_str 為嚴格 ISO 格式 (YYYY-MM-DD)，並轉換為指定的 strftime 格式
    (例如 TWSE 的 '%Y%m01' 或 TPEx 的 '%Y/%m/01')。
    若不符合 YYYY-MM-DD 格式則拋出 ValueError。
    """
    cleaned = clean_text(date_str)
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", cleaned):
        raise ValueError(
            f"Invalid date '{date_str}'. Expected ISO format 'YYYY-MM-DD' (e.g. '2026-10-28')."
        )
    try:
        dt = datetime.strptime(cleaned, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError(
            f"Invalid date '{date_str}'. Expected ISO format 'YYYY-MM-DD' (e.g. '2026-10-28')."
        ) from exc

    return dt.strftime(output_format)


def to_int(val: Optional[Union[str, int, float]], multiplier: int = 1) -> Optional[int]:
    """
    將含有千分位逗號的數字字串轉為整數，並可乘上指定倍率（如仟股/仟元乘以 1000）。
    若為 '--'、空字串或無法解析則回傳 None。
    """
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return int(round(val * multiplier))

    cleaned = clean_text(str(val)).replace(",", "")
    if "<" in cleaned and ">" in cleaned:
        cleaned = clean_text(re.sub(r"<[^>]+>", "", cleaned))
    if not cleaned or cleaned in ("--", "-", "---"):
        return None

    try:
        return int(round(float(cleaned) * multiplier))
    except ValueError:
        return None


def to_float(val: Optional[Union[str, int, float]]) -> Optional[float]:
    """
    將含有千分位逗號、正負號或 'X' 標記的價格/漲跌字串轉為 float。
    例如 '2,490.00' -> 2490.0, '+30.00' -> 30.0, 'X0.00' -> 0.0。
    若為 '--'、空字串或無法解析則回傳 None。
    """
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val)

    cleaned = clean_text(str(val)).replace(",", "")
    if "<" in cleaned and ">" in cleaned:
        cleaned = clean_text(re.sub(r"<[^>]+>", "", cleaned))
    if not cleaned or cleaned in ("--", "-", "---"):
        return None

    # 處理除權息不比價如 'X0.00' 或帶有特殊前綴的數值
    cleaned = cleaned.lstrip("Xx")
    try:
        return float(cleaned)
    except ValueError:
        match = re.search(r"[-+]?\d+(?:\.\d+)?", cleaned)
        if match:
            return float(match.group(0))
        return None


def normalize_ex_type(raw_type: Optional[str]) -> str:
    """
    正規化跨市場（TWSE / TPEx）除權息類別字串：
    統一移除前綴「除」字，使 TWSE 的 '息'/'權'/'權息' 與 TPEx 的 '除息'/'除權'/'除權息'
    統一標準化為 '息'、'權' 或 '權息'。
    """
    cleaned = clean_text(raw_type)
    if not cleaned:
        return ""
    return cleaned.replace("除", "").strip()


def merge_margin_and_sbl(
    margin_map: Dict[str, Dict[str, Any]],
    sbl_map: Dict[str, Dict[str, Any]],
    iso_date: str,
) -> List[Dict[str, Any]]:
    """
    跨市場共用（TWSE / TPEx）的融資融券表與借券賣出表 Outer Join 合併邏輯：
    - 融券相關欄位優先取自融資融券表 (margin_map)，若無信用交易資格則由借券賣出表 (sbl_map) 補齊。
    - 借券賣出相關欄位取自借券賣出表 (sbl_map)。
    """
    all_symbols = list(dict.fromkeys(list(margin_map.keys()) + list(sbl_map.keys())))
    results: List[Dict[str, Any]] = []

    for symbol in all_symbols:
        m = margin_map.get(symbol)
        s = sbl_map.get(symbol)
        short_src = m if m is not None else (s or {})

        name = (m["name"] if m and m.get("name") else (s["name"] if s else "")) or ""

        item = MarginTradingItem(
            symbol=symbol,
            name=name,
            date=iso_date,
            margin_buy=m["margin_buy"] if m else 0,
            margin_sell=m["margin_sell"] if m else 0,
            margin_cash_repay=m["margin_cash_repay"] if m else 0,
            margin_prev_balance=m["margin_prev_balance"] if m else 0,
            margin_balance=m["margin_balance"] if m else 0,
            margin_limit=m["margin_limit"] if m else 0,
            short_buy=short_src.get("short_buy", 0),
            short_sell=short_src.get("short_sell", 0),
            short_stock_repay=short_src.get("short_stock_repay", 0),
            short_prev_balance=short_src.get("short_prev_balance", 0),
            short_balance=short_src.get("short_balance", 0),
            short_limit=short_src.get("short_limit", 0),
            offset=m["offset"] if m else 0,
            sbl_prev_balance=s["sbl_prev_balance"] if s else 0,
            sbl_sell=s["sbl_sell"] if s else 0,
            sbl_repay=s["sbl_repay"] if s else 0,
            sbl_adjust=s["sbl_adjust"] if s else 0,
            sbl_balance=s["sbl_balance"] if s else 0,
            sbl_limit=s["sbl_limit"] if s else 0,
        )
        results.append(item.to_dict())

    return results
