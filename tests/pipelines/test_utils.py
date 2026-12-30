import subprocess
import sys
from unittest.mock import MagicMock

import pytest

from src.pipelines.utils import (
    attach_symbol_id,
    is_trading_day,
    iter_month_starts,
    iter_weekdays,
    log_missing_daily_data,
    normalize_exchange,
    parse_csv_list,
    resolve_date_mode,
    resolve_exchanges,
    resolve_trading_dates,
    to_simplified,
    to_traditional,
)


def test_convert_chinese_stock_names():
    assert to_simplified("臺積電 (2330) TSMC") == "台积电 (2330) TSMC"
    assert to_traditional("台积电 (2330) TSMC") == "臺積電 (2330) TSMC"


@pytest.mark.parametrize("text", [None, "", "0050", "TSMC"])
def test_convert_preserves_empty_and_non_chinese_text(text):
    assert to_simplified(text) == text
    assert to_traditional(text) == text


def test_iter_weekdays_skips_weekends():
    # 2026-12-18 (Fri) ~ 2026-12-21 (Mon)
    assert iter_weekdays("2026-12-18", "2026-12-21") == [
        "2026-12-18",
        "2026-12-21",
    ]


def test_iter_month_starts_crosses_year_boundary():
    assert iter_month_starts("2025-11-15", "2026-02-05") == [
        "2025-11-01",
        "2025-12-01",
        "2026-01-01",
        "2026-02-01",
    ]


def test_resolve_date_mode_variants_and_errors():
    assert resolve_date_mode(date="2026-12-20", start_date=None, end_date=None) == (
        "2026-12-20",
        "2026-12-20",
    )
    assert resolve_date_mode(date=None, start_date="2026-01-01", end_date="2026-03-31") == (
        "2026-01-01",
        "2026-03-31",
    )

    with pytest.raises(ValueError, match="Cannot combine"):
        resolve_date_mode(date="2026-12-20", start_date="2026-01-01", end_date=None)

    with pytest.raises(ValueError, match="--end-date requires --start-date"):
        resolve_date_mode(date=None, start_date=None, end_date="2026-12-20")


def test_parse_csv_list_deduplicates_and_splits_commas():
    assert parse_csv_list(["2330,2317", "2330", " 6118 "]) == ["2330", "2317", "6118"]
    assert parse_csv_list(None) is None


def test_attach_symbol_id_matches_and_tracks_skipped():
    rows = [
        {"symbol": "2330", "value": 1},
        {"symbol": "9999", "value": 2},
        {"symbol": "9999", "value": 3},
        {"symbol": "6118", "value": 4},
    ]
    matched, skipped = attach_symbol_id(rows, {"2330": 10, "6118": 20})
    assert [r["symbol_id"] for r in matched] == [10, 20]
    assert skipped == ["9999"]


def test_resolve_exchanges_and_normalize_exchange():
    assert resolve_exchanges("twse") == ["TWSE"]
    assert resolve_exchanges("all") == ["TWSE", "TPEX", "ESB"]
    assert normalize_exchange("上市") == "TWSE"
    assert normalize_exchange("上市臺灣創新板") == "TWSE"
    assert normalize_exchange("臺灣創新板") == "TWSE"
    assert normalize_exchange("創新板") == "TWSE"
    assert normalize_exchange("上櫃") == "TPEX"
    assert normalize_exchange("興櫃") == "ESB"
    assert normalize_exchange("nasdaq") == "NASDAQ"
    with pytest.raises(ValueError, match="Invalid market"):
        resolve_exchanges("crypto")


def test_resolve_trading_dates_respects_calendar_and_includes_saturday_makeup():
    class _CalDB:
        def __init__(self, rows):
            self.rows = rows

        def execute(self, query, params=None):
            return self.rows

    # 2018-12-21 (Fri, open), 2018-12-22 (Sat, makeup open), 2018-12-23 (Sun, closed), 2018-12-24 (Mon, holiday closed)
    db = _CalDB(
        [
            {"date": "2018-12-21", "is_trading_day": True},
            {"date": "2018-12-22", "is_trading_day": True},
            {"date": "2018-12-23", "is_trading_day": False},
            {"date": "2018-12-24", "is_trading_day": False},
        ]
    )
    assert resolve_trading_dates(db, "2018-12-21", "2018-12-24") == [
        "2018-12-21",
        "2018-12-22",
    ]
    assert is_trading_day(db, "2018-12-22") is True
    assert is_trading_day(db, "2018-12-24") is False

    # 日曆表為空時自動退回 iter_weekdays()
    empty_db = _CalDB([])
    assert resolve_trading_dates(empty_db, "2018-12-21", "2018-12-24") == [
        "2018-12-21",
        "2018-12-24",
    ]


def test_log_missing_daily_data_info_for_today_and_warning_for_past(monkeypatch):
    monkeypatch.setattr("src.pipelines.utils.db.today_taipei", lambda: "2026-12-30")
    log = MagicMock()

    log_missing_daily_data(log, dataset="日成交資訊", target_date="2026-12-30")
    log.info.assert_called_once()
    log.warning.assert_not_called()

    log.reset_mock()
    log_missing_daily_data(log, dataset="日成交資訊", target_date="2026-12-29")
    log.warning.assert_called_once()
    log.info.assert_not_called()


def test_pipeline_cli_invocation_emits_no_runpy_runtime_warning():
    result = subprocess.run(
        [
            sys.executable,
            "-W",
            "error::RuntimeWarning",
            "-m",
            "src.pipelines.stock_list.update",
            "--help",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr

