from contextlib import contextmanager
from typing import Any
from unittest.mock import MagicMock

from psycopg.types.json import Jsonb

from src.pipelines.broker_trading import sync_broker_trading
from src.pipelines.broker_trading._utils import DEFAULT_BROKER_TYPES
from src.pipelines.company_profiles import sync_company_profiles
from src.pipelines.company_profiles._utils import DEFAULT_COMPANY_TYPES
from src.pipelines.company_profiles.update import build_parser as build_company_profiles_parser
from src.pipelines.exright_dividends import sync_exright_dividends
from src.pipelines.financial_metrics import sync_financial_metrics
from src.pipelines.financial_metrics._utils import (
    DEFAULT_CHUNK_SIZE,
    DEFAULT_FINANCIAL_TYPES,
    DEFAULT_METRICS,
    compute_cumulative_eps,
)
from src.pipelines.financial_metrics.update import build_parser as build_financial_metrics_parser
from src.pipelines.institutional_investors import sync_institutional_investors
from src.pipelines.margin_trading import sync_margin_trading
from src.pipelines.market_indices import sync_market_indices
from src.pipelines.stock_list import sync_stock_list
from src.pipelines.stock_list._utils import DEFAULT_STOCK_LIST_TYPES
from src.pipelines.stock_prices import sync_stock_prices
from src.pipelines.stock_prices._utils import DEFAULT_PRICE_TYPES
from src.pipelines.trading_calendar import sync_trading_calendar
from src.providers.mops_fin.model import VALID_COMPARE_ITEMS


class _FakeDB:
    """輕量級 Fake DatabaseConnector，記錄 upsert_many 呼叫與回傳預設查詢結果。"""

    def __init__(self, stocks: list[dict[str, Any]] | None = None) -> None:
        self.stocks = (
            list(stocks)
            if stocks is not None
            else [
                {"id": 1, "symbol": "2330", "exchange": "TWSE", "type": "stock", "priority": 0},
                {"id": 2, "symbol": "6118", "exchange": "TPEX", "type": "stock", "priority": 0},
            ]
        )
        self.existing_profile_ids: set[int] = set()
        self.existing_dates: set[str] = set()
        self.market_indices: list[dict[str, Any]] = []
        self.calendar_rows: list[dict[str, Any]] = []
        self.updates: list[dict[str, Any]] = []
        self.upserts: list[dict[str, Any]] = []

    @contextmanager
    def transaction(self):
        yield self

    def execute(self, query: Any, params: Any = None):
        sql_str = str(query)
        if "FROM info.stocks_list" in sql_str:
            rows = list(self.stocks)
            if params and "exchanges" in params:
                rows = [r for r in rows if r["exchange"] in params["exchanges"]]
            if params and "types" in params:
                rows = [r for r in rows if r["type"] in params["types"]]
            if params and "symbols" in params:
                rows = [r for r in rows if r["symbol"] in params["symbols"]]
            return rows
        if "FROM info.company_profiles" in sql_str:
            return [{"symbol_id": sid} for sid in sorted(self.existing_profile_ids)]
        if "FROM info.market_indices" in sql_str:
            return list(self.market_indices)
        if "FROM info.trading_calendar" in sql_str:
            if params and "start_date" in params and "end_date" in params:
                return [
                    r
                    for r in self.calendar_rows
                    if params["start_date"] <= r["date"] <= params["end_date"]
                ]
            return list(self.calendar_rows)
        if "SELECT DISTINCT" in sql_str or "SELECT date FROM market.stock_prices" in sql_str:
            return [{"date": d} for d in sorted(self.existing_dates)]
        return []

    def update_many(
        self,
        table: str,
        records: list[dict[str, Any]],
        match_columns: list[str],
        update_columns: Any = None,
        schema: str | None = None,
        batch_size: int | None = None,
        merge_jsonb_columns: tuple[str, ...] = (),
    ) -> int:
        self.updates.append(
            {
                "schema": schema,
                "table": table,
                "records": list(records),
                "merge_jsonb_columns": merge_jsonb_columns,
                "match_columns": list(match_columns),
                "update_columns": list(update_columns) if update_columns is not None else None,
            }
        )
        return len(records)

    def upsert_many(
        self,
        table: str,
        records: list[dict[str, Any]],
        conflict_columns: list[str],
        update_columns: Any = None,
        schema: str | None = None,
        batch_size: int | None = None,
        merge_jsonb_columns: tuple[str, ...] = (),
    ) -> int:
        if (schema, table) == ("info", "market_indices"):
            existing_keys = {
                (r["exchange"], r["index_type"], r["category"], r["name"])
                for r in self.market_indices
            }
            next_id = max((int(r["id"]) for r in self.market_indices), default=0) + 1
            for rec in records:
                key = (rec["exchange"], rec["index_type"], rec["category"], rec["name"])
                if key not in existing_keys:
                    self.market_indices.append(
                        {
                            "id": next_id,
                            "exchange": rec["exchange"],
                            "index_type": rec["index_type"],
                            "category": rec["category"],
                            "name": rec["name"],
                        }
                    )
                    existing_keys.add(key)
                    next_id += 1
        self.upserts.append(
            {
                "schema": schema,
                "table": table,
                "records": list(records),
                "merge_jsonb_columns": merge_jsonb_columns,
                "conflict_columns": list(conflict_columns),
                "update_columns": list(update_columns) if update_columns is not None else None,
            }
        )
        return len(records)


def test_sync_stock_list_filters_default_types_and_preserves_priority():
    db = _FakeDB()
    twse = MagicMock()
    twse.get_list.return_value = [
        {
            "symbol": "2330",
            "name": "台積電",
            "type": "stock",
            "isin_code": "TW0002330008",
            "listing_date": "1994-09-05",
            "market": "上市",
            "industry": "半導體業",
            "cfi_code": "ESVUFR",
        },
        {
            "symbol": "0050",
            "name": "元大台灣50",
            "type": "etf",
            "isin_code": "TW0000050004",
            "listing_date": "2003-06-30",
            "market": "上市",
            "industry": None,
            "cfi_code": "CEOGEU",
        },
        {
            "symbol": "030001",
            "name": "某權證",
            "type": "warrant",
            "isin_code": "TW23030001",
            "listing_date": "2026-01-01",
            "market": "上市",
            "industry": None,
            "cfi_code": "RWSCCA",
        },
    ]

    mops = MagicMock()
    mops.get_list.side_effect = [
        [{"symbol": "2330", "company_english_abbreviation": "TSMC"}],
        [],
        [],
    ]

    written = sync_stock_list(db, client=twse, mops_client=mops)
    assert written == 2
    # 2330 已存在 -> 走 update_many（不消耗 IDENTITY 序號）；0050 為新標的 -> 走 upsert_many
    assert len(db.updates) == 1
    assert len(db.upserts) == 1
    # 確認 market='all' 只抓 twse/tpex/esb，不抓 pub
    assert [c.kwargs["market"] for c in mops.get_list.call_args_list] == [
        "twse",
        "tpex",
        "esb",
    ]
    update_call = db.updates[0]
    assert (update_call["schema"], update_call["table"]) == ("info", "stocks_list")
    assert update_call["match_columns"] == ["symbol"]
    assert "exchange" in update_call["update_columns"]
    assert "priority" not in update_call["update_columns"]
    assert "is_tradable" not in update_call["update_columns"]
    assert update_call["merge_jsonb_columns"] == ("display_name",)
    assert update_call["records"][0]["symbol"] == "2330"
    assert update_call["records"][0]["priority"] == 0
    assert update_call["records"][0]["exchange"] == "TWSE"
    assert isinstance(update_call["records"][0]["display_name"], Jsonb)
    assert update_call["records"][0]["display_name"].obj == {
        "zh-TW": "台積電",
        "zh-CN": "台积电",
        "en": "TSMC",
    }

    upsert_call = db.upserts[0]
    assert (upsert_call["schema"], upsert_call["table"]) == ("info", "stocks_list")
    assert upsert_call["conflict_columns"] == ["symbol"]
    assert "priority" not in upsert_call["update_columns"]
    assert "is_tradable" not in upsert_call["update_columns"]
    assert upsert_call["merge_jsonb_columns"] == ("display_name",)
    assert upsert_call["records"][0]["symbol"] == "0050"
    # ETF 不在 MOPS 列表中，不填入空的 en（搭配 merge_jsonb_columns 保留其他來源英文）
    assert upsert_call["records"][0]["display_name"].obj == {"zh-TW": "元大台灣50", "zh-CN": "元大台湾50"}


def test_stock_list_only_inserts_new_symbols_to_avoid_id_gaps():
    # 全部已存在：只執行 update_many，不呼叫 upsert_many
    db_existing = _FakeDB()
    twse = MagicMock()
    twse.get_list.return_value = [
        {"symbol": "2330", "name": "台積電", "type": "stock", "market": "上市"},
        {"symbol": "6118", "name": "建達", "type": "stock", "market": "上櫃"},
    ]
    assert sync_stock_list(db_existing, include_english=False, client=twse) == 2
    assert len(db_existing.updates) == 1
    assert len(db_existing.updates[0]["records"]) == 2
    assert db_existing.upserts == []

    # 空資料表初始化：只執行 upsert_many，不呼叫 update_many
    db_empty = _FakeDB(stocks=[])
    assert sync_stock_list(db_empty, include_english=False, client=twse) == 2
    assert db_empty.updates == []
    assert len(db_empty.upserts) == 1
    assert len(db_empty.upserts[0]["records"]) == 2


def test_stock_list_mops_failure_degrades_gracefully():
    db = _FakeDB()
    twse = MagicMock()
    twse.get_list.return_value = [
        {
            "symbol": "2330",
            "name": "台積電",
            "type": "stock",
            "isin_code": "TW0002330008",
            "listing_date": "1994-09-05",
            "market": "上市",
            "industry": "半導體業",
            "cfi_code": "ESVUFR",
        }
    ]
    mops = MagicMock()
    mops.get_list.side_effect = RuntimeError("MOPS timeout")

    written = sync_stock_list(db, market="twse", client=twse, mops_client=mops)
    assert written == 1
    assert db.updates[0]["records"][0]["exchange"] == "TWSE"
    assert db.updates[0]["records"][0]["display_name"].obj == {
        "zh-TW": "台積電",
        "zh-CN": "台积电",
    }


def test_stock_list_missing_name_does_not_overwrite_translations():
    db = _FakeDB()
    twse = MagicMock()
    twse.get_list.return_value = [{"symbol": "2330", "name": None, "type": "stock", "market": "上市"}]
    sync_stock_list(db, include_english=False, client=twse)
    assert db.updates[0]["records"][0]["display_name"].obj == {}


def test_stock_list_normalizes_innovation_board_to_stock_and_twse():
    db = _FakeDB(stocks=[])
    twse = MagicMock()
    twse.get_list.return_value = [
        {
            "symbol": "6854",
            "name": "錼創科技-KY創",
            "type": "innovation_board",
            "isin_code": "KYG7148D1025",
            "listing_date": "2022-08-18",
            "market": "上市臺灣創新板",
            "industry": "光電業",
            "cfi_code": "ESVUFR",
        }
    ]
    written = sync_stock_list(db, include_english=False, client=twse)
    assert written == 1
    rec = db.upserts[0]["records"][0]
    assert rec["symbol"] == "6854"
    assert rec["type"] == "stock"
    assert rec["exchange"] == "TWSE"


def test_sync_company_profiles_only_missing_and_exact_columns():
    db = _FakeDB()
    db.existing_profile_ids = {2}
    mops = MagicMock()
    mops.get_company_info.return_value = [
        {"symbol": "2330", "company_abbreviation": "台積電", "capital_amount": 259327332420, "extra_ignored": "x"}
    ]

    written = sync_company_profiles(db, only_missing=True, client=mops)
    assert written == 1
    mops.get_company_info.assert_called_once_with(symbol="2330")
    record = db.upserts[0]["records"][0]
    assert record["symbol_id"] == 1
    assert record["company_abbreviation"] == "台積電"
    assert "extra_ignored" not in record
    assert "symbol" not in record


def test_sync_stock_prices_daily_mode_default_and_skip_existing():
    db = _FakeDB(
        stocks=[
            {"id": 1, "symbol": "2330", "exchange": "TWSE", "type": "stock", "priority": 0},
            {"id": 2, "symbol": "6118", "exchange": "TPEX", "type": "stock", "priority": 0},
            {"id": 3, "symbol": "7701", "exchange": "ESB", "type": "stock", "priority": 0},
        ]
    )
    db.existing_dates = {"2026-10-01"}
    twse = MagicMock()
    twse.get_daily_stock_prices.return_value = [
        {"symbol": "2330", "date": "2026-10-02", "open": 100, "high": 105, "low": 99, "close": 102, "volume": 1000, "value": 102000, "price_change": 2, "transaction": 50},
        {"symbol": "9999", "date": "2026-10-02", "open": 10, "high": 11, "low": 9, "close": 10.5, "volume": 100, "value": 1050, "price_change": 0.5, "transaction": 1},
    ]
    tpex = MagicMock()
    tpex.get_daily_stock_prices.return_value = [
        {"symbol": "6118", "date": "2026-10-02", "open": 16, "high": 17, "low": 16, "close": 16.5, "volume": 500, "value": 8250, "price_change": 0.5, "transaction": 10},
    ]

    written = sync_stock_prices(
        db,
        start_date="2026-10-01",
        end_date="2026-10-02",
        skip_existing=True,
        twse_client=twse,
        tpex_client=tpex,
    )
    assert written == 2
    twse.get_daily_stock_prices.assert_called_once_with(date="2026-10-02")
    tpex.get_daily_stock_prices.assert_called_once_with(date="2026-10-02")
    assert set(db.upserts[0]["records"][0].keys()) == {
        "symbol_id",
        "date",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "value",
    }
    assert {r["symbol_id"] for r in db.upserts[0]["records"]} == {1, 2}
    assert db.upserts[0]["conflict_columns"] == ["symbol_id", "date"]


def test_sync_stock_prices_symbol_mode_dispatches_markets_and_filters_range():
    db = _FakeDB(
        stocks=[
            {"id": 1, "symbol": "2330", "exchange": "TWSE", "type": "stock", "priority": 0},
            {"id": 2, "symbol": "6118", "exchange": "TPEX", "type": "stock", "priority": 0},
            {"id": 3, "symbol": "7701", "exchange": "ESB", "type": "stock", "priority": 0},
        ]
    )
    twse = MagicMock()
    twse.get_stock_price.return_value = [
        {"symbol": "2330", "date": "2026-10-01", "open": 100, "high": 105, "low": 99, "close": 102, "volume": 1000, "value": 102000, "price_change": 2, "transaction": 50},
        {"symbol": "2330", "date": "2026-10-05", "open": 102, "high": 106, "low": 101, "close": 104, "volume": 2000, "value": 208000, "price_change": 2, "transaction": 60},
    ]
    tpex = MagicMock()
    tpex.get_stock_price.return_value = [
        {"symbol": "6118", "date": "2026-10-02", "open": 16, "high": 17, "low": 16, "close": 16.5, "volume": 500, "value": 8250, "price_change": 0.5, "transaction": 10},
    ]

    written = sync_stock_prices(
        db,
        start_date="2026-10-01",
        end_date="2026-10-03",
        symbols=["2330", "6118", "7701"],
        twse_client=twse,
        tpex_client=tpex,
    )
    assert written == 2
    assert set(db.upserts[0]["records"][0].keys()) == {
        "symbol_id",
        "date",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "value",
    }
    assert db.upserts[0]["conflict_columns"] == ["symbol_id", "date"]


def test_sync_institutional_investors_and_skip_existing():
    db = _FakeDB()
    db.existing_dates = {"2026-12-18"}
    twse = MagicMock()
    twse.get_institutional_investors.return_value = [
        {
            "symbol": "2330",
            "name": "台積電",
            "date": "2026-12-21",
            "foreign_buy": 100,
            "foreign_sell": 50,
            "foreign_dealer_buy": 0,
            "foreign_dealer_sell": 0,
            "trust_buy": 10,
            "trust_sell": 5,
            "dealer_self_buy": 2,
            "dealer_self_sell": 1,
            "dealer_hedge_buy": 3,
            "dealer_hedge_sell": 4,
        }
    ]
    tpex = MagicMock()
    tpex.get_institutional_investors.return_value = []

    written = sync_institutional_investors(
        db,
        start_date="2026-12-18",
        end_date="2026-12-21",
        skip_existing=True,
        twse_client=twse,
        tpex_client=tpex,
    )
    assert written == 1
    # 2026-12-18 skipped, Sat/Sun skipped -> only 2026-12-21 called
    twse.get_institutional_investors.assert_called_once_with(date="2026-12-21")
    rec = db.upserts[0]["records"][0]
    assert "name" not in rec and "symbol" not in rec
    assert rec["symbol_id"] == 1


def test_sync_margin_trading_strips_name_and_symbol():
    db = _FakeDB()
    twse = MagicMock()
    twse.get_margin_trading.return_value = [
        {
            "symbol": "2330",
            "name": "台積電",
            "date": "2026-12-21",
            "margin_buy": 1000,
            "margin_sell": 500,
            "margin_cash_repay": 0,
            "margin_prev_balance": 10000,
            "margin_balance": 10500,
            "margin_limit": 50000,
            "short_buy": 0,
            "short_sell": 0,
            "short_stock_repay": 0,
            "short_prev_balance": 100,
            "short_balance": 100,
            "short_limit": 5000,
            "offset": 0,
            "sbl_prev_balance": 0,
            "sbl_sell": 0,
            "sbl_repay": 0,
            "sbl_adjust": 0,
            "sbl_balance": 0,
            "sbl_limit": 10000,
        }
    ]
    tpex = MagicMock()
    tpex.get_margin_trading.return_value = []

    written = sync_margin_trading(db, date="2026-12-21", twse_client=twse, tpex_client=tpex)
    assert written == 1
    rec = db.upserts[0]["records"][0]
    assert rec["symbol_id"] == 1
    assert "offset" in rec
    assert "name" not in rec


def test_sync_broker_trading_maps_columns_and_conflict_keys():
    db = _FakeDB()
    yahoo = MagicMock()
    yahoo.get_broker_trading.side_effect = [
        [
            {
                "symbol": "2330",
                "date": "2026-12-21",
                "side": "buy",
                "rank": 1,
                "broker_name": "凱基台北",
                "buy_volume": 5000,
                "sell_volume": 1000,
            }
        ],
        [],
    ]

    written = sync_broker_trading(db, skip_calendar_check=True, client=yahoo)
    assert written == 1
    rec = db.upserts[0]["records"][0]
    assert rec["symbol_id"] == 1
    assert set(rec.keys()) == {
        "symbol_id",
        "date",
        "side",
        "rank",
        "broker_name",
        "buy_volume",
        "sell_volume",
    }
    assert db.upserts[0]["conflict_columns"] == ["symbol_id", "date", "side", "broker_name"]


def test_sync_broker_trading_skips_non_trading_day(monkeypatch):
    monkeypatch.setattr(
        "src.pipelines.broker_trading.update.today_taipei", lambda: "2026-12-25"
    )
    db = _FakeDB()
    db.calendar_rows = [{"date": "2026-12-25", "is_trading_day": False}]
    yahoo = MagicMock()

    written = sync_broker_trading(db, client=yahoo)
    assert written == 0
    yahoo.get_broker_trading.assert_not_called()


def test_financial_metrics_defaults_all_34_and_computes_cumulative_eps():
    assert set(DEFAULT_METRICS) == VALID_COMPARE_ITEMS
    assert len(DEFAULT_METRICS) == 34
    assert DEFAULT_CHUNK_SIZE == 1000
    assert build_financial_metrics_parser().parse_args([]).chunk_size == 1000
    assert build_company_profiles_parser().parse_args([]).batch_size == 200
    for default_types in (
        DEFAULT_STOCK_LIST_TYPES,
        DEFAULT_PRICE_TYPES,
        DEFAULT_BROKER_TYPES,
        DEFAULT_COMPANY_TYPES,
        DEFAULT_FINANCIAL_TYPES,
    ):
        assert "innovation_board" in default_types

    cum = compute_cumulative_eps(
        [
            {"symbol_id": 1, "date": "2026-04-01", "metric": "EPS", "value": 10.5},
            {"symbol_id": 1, "date": "2026-01-01", "metric": "EPS", "value": 8.2},
            {"symbol_id": 1, "date": "2026-07-01", "metric": "EPS", "value": 11.3},
            {"symbol_id": 1, "date": "2025-10-01", "metric": "EPS", "value": 9.0},
        ]
    )
    assert cum == [
        {"symbol_id": 1, "date": "2025-10-01", "metric": "CUMULATIVE_EPS", "value": 9.0},
        {"symbol_id": 1, "date": "2026-01-01", "metric": "CUMULATIVE_EPS", "value": 8.2},
        {"symbol_id": 1, "date": "2026-04-01", "metric": "CUMULATIVE_EPS", "value": 18.7},
        {"symbol_id": 1, "date": "2026-07-01", "metric": "CUMULATIVE_EPS", "value": 30.0},
    ]

    db = _FakeDB()
    mops_fin = MagicMock()
    mops_fin.get_dataset.return_value = [
        {"symbol": "2330", "date": "2026-01-01", "value": 10.0},
        {"symbol": "2330", "date": "2026-04-01", "value": 12.0},
    ]
    written = sync_financial_metrics(
        db,
        metrics=["EPS"],
        include_cumulative_eps=True,
        client=mops_fin,
    )
    # 2 quarterly EPS + 2 CUMULATIVE_EPS
    assert written == 4
    metrics_written = {r["metric"] for r in db.upserts[0]["records"]}
    assert metrics_written == {"EPS", "CUMULATIVE_EPS"}


def test_sync_exright_dividends_single_day_vs_range_mode():
    db = _FakeDB()
    twse = MagicMock()
    twse.get_exright_announcements.return_value = [
        {
            "symbol": "2330",
            "name": "台積電",
            "date": "2026-12-25",
            "ex_type": "息",
            "stock_dividend_ratio": None,
            "cash_increase_ratio": None,
            "subscription_price": None,
            "cash_dividend": 4.5,
        }
    ]
    twse.get_stock_dividend.return_value = [
        {
            "symbol": "2330",
            "name": "台積電",
            "date": "2026-12-21",
            "ex_type": "息",
            "before_close": 1000.0,
            "reference_price": 995.5,
            "right_and_dividend_value": 4.5,
            "limit_up": 1095.0,
            "limit_down": 896.0,
            "opening_reference_price": 995.5,
            "ex_dividend_reference_price": 995.5,
        }
    ]
    tpex = MagicMock()
    tpex.get_exright_announcements.return_value = []
    tpex.get_stock_dividend.return_value = []

    single_summary = sync_exright_dividends(
        db,
        date="2026-12-21",
        twse_client=twse,
        tpex_client=tpex,
    )
    assert single_summary == {"announcements": 1, "results": 1}

    db.upserts.clear()
    range_summary = sync_exright_dividends(
        db,
        start_date="2026-01-01",
        end_date="2026-12-21",
        twse_client=twse,
        tpex_client=tpex,
    )
    # Range mode defaults to backfilling results only
    assert range_summary == {"announcements": 0, "results": 1}
    assert db.upserts[0]["table"] == "exright_results"


def test_sync_market_indices_upserts_master_ohlc_close_only_and_statistics():
    db = _FakeDB()
    twse = MagicMock()
    twse.get_daily_market_summary.return_value = {
        "indices": [
            {
                "exchange": "TWSE",
                "index_type": "price",
                "category": "TWSE",
                "name": "發行量加權股價指數",
                "date": "2026-12-24",
                "open": None,
                "high": None,
                "low": None,
                "close": 38040.02,
                "change": 768.89,
                "change_pct": 2.06,
            },
            {
                "exchange": "TWSE",
                "index_type": "return",
                "category": "TWSE",
                "name": "發行量加權股價報酬指數",
                "date": "2026-12-24",
                "open": None,
                "high": None,
                "low": None,
                "close": 88099.85,
                "change": 1780.73,
                "change_pct": 2.06,
            },
        ],
        "statistics": [
            {
                "exchange": "TWSE",
                "date": "2026-12-24",
                "total_value": 588294518817,
                "total_volume": 7991929712,
                "total_transactions": 2868682,
                "stock_value": 545221015729,
                "stock_volume": 3491141835,
                "stock_transactions": 2308921,
                "up_count": 651,
                "limit_up_count": 18,
                "down_count": 321,
                "limit_down_count": 1,
                "unchanged_count": 105,
                "untraded_count": 7,
                "no_comparison_count": 7,
            }
        ],
    }
    twse.get_sector_indices_ohlc.return_value = [
        {
            "exchange": "TWSE",
            "index_type": "price",
            "category": "TWSE",
            "name": "發行量加權股價指數",
            "date": "2026-12-24",
            "open": 37500.0,
            "high": 38100.0,
            "low": 37450.0,
            "close": 38040.02,
            "change": 768.89,
            "change_pct": 2.06,
        },
        {
            "exchange": "TWSE",
            "index_type": "price",
            "category": "TWSE",
            "name": "電子工業類指數",
            "date": "2026-12-24",
            "open": 1510.0,
            "high": 1550.0,
            "low": 1505.0,
            "close": 1540.0,
            "change": 40.0,
            "change_pct": 2.67,
        },
    ]
    tpex = MagicMock()
    tpex.get_market_indices.return_value = [
        {
            "exchange": "TPEX",
            "index_type": "price",
            "category": "TPEX",
            "name": "櫃買指數",
            "date": "2026-12-24",
            "open": 290.5,
            "high": 291.0,
            "low": 289.8,
            "close": 290.22,
            "change": 0.28,
            "change_pct": None,
        }
    ]
    tpex.get_market_statistics.return_value = [
        {
            "exchange": "TPEX",
            "date": "2026-12-24",
            "listed_count": 903,
            "total_capital": 849432000000,
            "total_market_cap": 8149052000000,
            "total_value": 140946000000,
            "total_volume": 693105000,
            "up_count": 477,
            "limit_up_count": 27,
            "down_count": 305,
            "limit_down_count": 5,
            "unchanged_count": 89,
            "untraded_count": 32,
        }
    ]

    summary = sync_market_indices(
        db,
        date="2026-12-24",
        twse_client=twse,
        tpex_client=tpex,
    )
    # 4 unique indices: 加權、加權報酬、電子工業類、櫃買指數
    assert summary["master"] == 4
    assert summary["statistics"] == 2
    # 1 close-only (加權報酬) + 3 OHLC (加權、電子工業類、櫃買指數)
    assert summary["index_prices"] == 4
    twse.get_sector_indices_ohlc.assert_called_once_with(date="2026-12-24")
    twse.get_taiex_ohlc.assert_not_called()

    # 驗證 MI_INDEX 僅更新 close（不覆蓋 OHLC），而 OHLC 寫入更新 open/high/low/close
    price_upserts = [u for u in db.upserts if u["table"] == "index_prices"]
    close_only_calls = [u for u in price_upserts if u["update_columns"] == ["close"]]
    ohlc_calls = [
        u for u in price_upserts if u["update_columns"] == ["open", "high", "low", "close"]
    ]
    assert len(close_only_calls) == 1
    assert len(close_only_calls[0]["records"]) == 1
    assert len(ohlc_calls) == 1
    assert len(ohlc_calls[0]["records"]) == 3

    # 驗證 --target taiex 仍可單獨回補 1999~2004 早期加權指數 OHLC
    db.upserts.clear()
    twse.get_taiex_ohlc.return_value = [
        {
            "exchange": "TWSE",
            "index_type": "price",
            "category": "TWSE",
            "name": "發行量加權股價指數",
            "date": "1999-01-05",
            "open": 6310.41,
            "high": 6310.41,
            "low": 6111.64,
            "close": 6152.43,
            "change": None,
            "change_pct": None,
        }
    ]
    taiex_summary = sync_market_indices(
        db,
        target="taiex",
        date="1999-01-05",
        twse_client=twse,
        tpex_client=tpex,
    )
    assert taiex_summary["index_prices"] == 1
    twse.get_taiex_ohlc.assert_called_once_with(date="1999-01-01")


def test_sync_trading_calendar_annual_and_historical_saturday_makeup():
    db = _FakeDB()
    twse = MagicMock()
    twse.get_holiday_schedule.return_value = [
        {"date": "2026-01-01", "name": "中華民國開國紀念日", "description": "放假", "is_trading_day": False},
        {"date": "2026-01-02", "name": "國曆新年開始交易日", "description": "開始交易", "is_trading_day": True},
        {"date": "2026-02-12", "name": "市場無交易，僅辦理結算交割作業", "description": None, "is_trading_day": False},
    ]

    written = sync_trading_calendar(db, years=[2026], twse_client=twse)
    assert written == 365
    cal_by_date = {r["date"]: r for r in db.upserts[0]["records"]}
    assert cal_by_date["2026-01-01"]["is_trading_day"] is False
    assert cal_by_date["2026-01-01"]["day_type"] == "holiday"
    assert cal_by_date["2026-01-02"]["is_trading_day"] is True
    assert cal_by_date["2026-01-02"]["day_type"] == "trading_day"
    assert cal_by_date["2026-02-12"]["is_trading_day"] is False
    assert cal_by_date["2026-02-12"]["day_type"] == "settlement_only"

    # 測試歷史模式：2018-12-22 週六補班開盤日應標記 makeup_trading_day 且 is_trading_day=True
    db.upserts.clear()
    twse.get_taiex_ohlc.return_value = [
        {"date": "2018-12-21"},
        {"date": "2018-12-22"},  # Saturday makeup session
    ]
    hist_written = sync_trading_calendar(
        db,
        history=True,
        start_date="2018-12-21",
        end_date="2018-12-24",
        twse_client=twse,
    )
    assert hist_written == 4
    hist_by_date = {r["date"]: r for r in db.upserts[0]["records"]}
    assert hist_by_date["2018-12-22"]["is_trading_day"] is True
    assert hist_by_date["2018-12-22"]["day_type"] == "makeup_trading_day"
    assert hist_by_date["2018-12-23"]["day_type"] == "weekend"
    assert hist_by_date["2018-12-24"]["day_type"] == "holiday"
