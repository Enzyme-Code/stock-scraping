"""跨 Pipeline 共用的日期與台灣時區輔助函式。"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def get_taipei_tz() -> tzinfo:
    """取得台灣時區（Asia/Taipei）；缺乏系統時區資料庫時 fallback 為 UTC+8。"""
    try:
        return ZoneInfo("Asia/Taipei")
    except (ZoneInfoNotFoundError, KeyError):
        return timezone(timedelta(hours=8))


def today_taipei() -> str:
    """回傳台灣時間今日的 ISO 日期字串（YYYY-MM-DD）。"""
    return datetime.now(get_taipei_tz()).strftime("%Y-%m-%d")


def _parse_iso_date(date_str: str) -> date:
    """嚴格解析 YYYY-MM-DD 為 date 物件。"""
    try:
        return datetime.strptime(date_str.strip(), "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError(
            f"Invalid date '{date_str}'. Expected ISO format 'YYYY-MM-DD'."
        ) from exc


def iter_weekdays(start_date: str, end_date: str) -> list[str]:
    """產生 [start_date, end_date] 區間內所有週一至週五的 ISO 日期清單。"""
    start = _parse_iso_date(start_date)
    end = _parse_iso_date(end_date)
    if start > end:
        raise ValueError(
            f"start_date ({start_date}) cannot be after end_date ({end_date})."
        )

    dates: list[str] = []
    current = start
    while current <= end:
        if current.weekday() < 5:
            dates.append(current.isoformat())
        current += timedelta(days=1)
    return dates


def iter_month_starts(start_date: str, end_date: str) -> list[str]:
    """產生 [start_date, end_date] 區間涵蓋的每個月份 1 號 ISO 日期清單。"""
    start = _parse_iso_date(start_date)
    end = _parse_iso_date(end_date)
    if start > end:
        raise ValueError(
            f"start_date ({start_date}) cannot be after end_date ({end_date})."
        )

    months: list[str] = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        months.append(f"{year:04d}-{month:02d}-01")
        if month == 12:
            year += 1
            month = 1
        else:
            month += 1
    return months
