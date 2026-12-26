"""trading_calendar Pipeline 專屬日期與日曆展開工具。"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Mapping, Sequence


def _iter_all_dates(start: date, end: date) -> list[date]:
    days: list[date] = []
    cur = start
    while cur <= end:
        days.append(cur)
        cur += timedelta(days=1)
    return days


def build_calendar_from_holidays(
    year: int,
    holiday_rows: Sequence[Mapping[str, Any]],
    *,
    exchange: str = "TWSE",
) -> list[dict[str, Any]]:
    """
    以 TWSE 官方開休市日期表 (holidaySchedule) 展開指定年度 365/366 天完整日曆紀錄：
    - 平日預設 trading_day (is_trading_day=True)、六日預設 weekend (is_trading_day=False)。
    - 套用官方開休市公告（國定假日標記 holiday、僅辦理結算交割日標記 settlement_only、開始／最後交易日保留 is_trading_day=True）。
    """
    holiday_map: dict[str, Mapping[str, Any]] = {}
    for row in holiday_rows:
        d_str = str(row.get("date") or "").strip()
        if d_str:
            holiday_map[d_str] = row

    records: list[dict[str, Any]] = []
    for cur in _iter_all_dates(date(year, 1, 1), date(year, 12, 31)):
        iso = cur.isoformat()
        is_weekend = cur.weekday() >= 5
        notice = holiday_map.get(iso)

        if notice is not None:
            name = str(notice.get("name") or "").strip() or None
            desc = notice.get("description")
            is_open = bool(notice.get("is_trading_day", False))
            if is_open:
                day_type = "makeup_trading_day" if is_weekend else "trading_day"
            elif name and "無交易" in name:
                day_type = "settlement_only"
            else:
                day_type = "holiday"
            records.append(
                {
                    "exchange": exchange,
                    "date": iso,
                    "is_trading_day": is_open,
                    "day_type": day_type,
                    "holiday_name": name,
                    "description": desc,
                    "source": "HOLIDAY_SCHEDULE",
                }
            )
        else:
            records.append(
                {
                    "exchange": exchange,
                    "date": iso,
                    "is_trading_day": not is_weekend,
                    "day_type": "weekend" if is_weekend else "trading_day",
                    "holiday_name": None,
                    "description": None,
                    "source": "HOLIDAY_SCHEDULE",
                }
            )

    return records


def build_calendar_from_history(
    start_date: str,
    end_date: str,
    trading_dates: set[str],
    *,
    exchange: str = "TWSE",
) -> list[dict[str, Any]]:
    """
    依據加權指數 (MI_5MINS_HIST) 實際開盤日期集合展開 [start_date, end_date] 完整歷史日曆：
    - 在實際開盤日內且為週六 -> makeup_trading_day（週六補班開盤）
    - 在實際開盤日內且為平日 -> trading_day
    - 不在開盤日內且為六日 -> weekend
    - 不在開盤日內且為平日 -> holiday（自動涵蓋國定假日與颱風假等臨時休市日）
    """
    start = date.fromisoformat(start_date)
    end = date.fromisoformat(end_date)
    if start > end:
        raise ValueError(f"start_date ({start_date}) cannot be after end_date ({end_date}).")

    records: list[dict[str, Any]] = []
    for cur in _iter_all_dates(start, end):
        iso = cur.isoformat()
        is_weekend = cur.weekday() >= 5
        is_open = iso in trading_dates

        if is_open and is_weekend:
            day_type = "makeup_trading_day"
            holiday_name = "週六補班開盤"
        elif is_open:
            day_type = "trading_day"
            holiday_name = None
        elif is_weekend:
            day_type = "weekend"
            holiday_name = None
        else:
            day_type = "holiday"
            holiday_name = None

        records.append(
            {
                "exchange": exchange,
                "date": iso,
                "is_trading_day": is_open,
                "day_type": day_type,
                "holiday_name": holiday_name,
                "description": None,
                "source": "MI_5MINS_HIST",
            }
        )

    return records
