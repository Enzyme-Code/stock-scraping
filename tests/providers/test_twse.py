from unittest.mock import MagicMock
import pytest

from src.providers import TwseClient


def test_twse_get_list_returns_cleaned_list_of_dicts():
    """驗證 TwseClient.get_list() 正確回傳符合 model 定義與 ISO 日期格式的 list[dict]。"""
    sample_html = """
    <html><body><table>
        <tr><td bgcolor=#D5FFD5>有價證券代號及名稱 </td><td>ISIN</td><td>上市日</td><td>市場別</td><td>產業別</td><td>CFICode</td><td>備註</td></tr>
        <tr><td colspan=7><B> 股票 <B></td></tr>
        <tr><td>1101\u3000台泥</td><td>TW0001101004</td><td>1962/02/09</td><td>上市</td><td>水泥工業</td><td>ESVUFR</td><td></td></tr>
        <tr><td colspan=7><B> ETF <B></td></tr>
        <tr><td>0050\u3000元大台灣50</td><td>TW0000050004</td><td>2003/06/30</td><td>上市</td><td></td><td>CEOGEU</td><td></td></tr>
    </table></body></html>
    """
    mock_session = MagicMock()
    mock_response = MagicMock()
    mock_response.content = sample_html.encode("cp950")
    mock_session.request.return_value = mock_response

    client = TwseClient(session=mock_session, sleep_range=(0.0, 0.0))
    data = client.get_list(market="twse")

    assert isinstance(data, list)
    assert len(data) == 2
    assert data[0] == {
        "symbol": "1101",
        "name": "台泥",
        "type": "stock",
        "isin_code": "TW0001101004",
        "listing_date": "1962-02-09",
        "market": "上市",
        "industry": "水泥工業",
        "cfi_code": "ESVUFR",
    }
    assert data[1]["symbol"] == "0050"
    assert data[1]["type"] == "etf"
    assert data[1]["industry"] is None


def test_twse_get_stock_price_returns_cleaned_list_of_dicts():
    """驗證 TwseClient.get_stock_price() 正確回傳轉型後的數值與 ISO 日期格式 list[dict]。"""
    sample_json = {
        "stat": "OK",
        "date": "20261028",
        "data": [
            [
                "115/10/01",
                "20,666,092",
                "51,702,445,610",
                "2,490.00",
                "2,510.00",
                "2,485.00",
                "2,510.00",
                "+30.00",
                "57,634",
                "",
            ]
        ],
    }
    mock_session = MagicMock()
    mock_response = MagicMock()
    mock_response.json.return_value = sample_json
    mock_session.request.return_value = mock_response

    client = TwseClient(session=mock_session, sleep_range=(0.0, 0.0))
    data = client.get_stock_price(symbol="2330", date="2026-10-28")

    assert isinstance(data, list)
    assert len(data) == 1
    assert data[0] == {
        "symbol": "2330",
        "date": "2026-10-01",
        "volume": 20666092,
        "value": 51702445610,
        "open": 2490.0,
        "high": 2510.0,
        "low": 2485.0,
        "close": 2510.0,
        "price_change": 30.0,
        "transaction": 57634,
    }


def test_twse_get_daily_stock_prices_parses_mi_index_signs_and_skips_untraded():
    """驗證 TwseClient.get_daily_stock_prices() 正確解析 MI_INDEX 的正負號、除權息 X 標記與略過無成交標的。"""
    sample_json = {
        "stat": "OK",
        "date": "20040211",
        "tables": [
            {"title": "價格指數", "fields": ["指數", "收盤指數"], "data": [["發行量加權股價指數", "6,500"]]},
            {
                "title": "093年02月11日 每日收盤行情(全部(不含權證、牛熊證、可展延牛熊證))",
                "fields": [
                    "證券代號",
                    "證券名稱",
                    "成交股數",
                    "成交筆數",
                    "成交金額",
                    "開盤價",
                    "最高價",
                    "最低價",
                    "收盤價",
                    "漲跌(+/-)",
                    "漲跌價差",
                ],
                "data": [
                    [
                        "1101",
                        "台泥",
                        "44,990,547",
                        "5,708",
                        "875,661,311",
                        "19.90",
                        "19.90",
                        "19.10",
                        "19.30",
                        "<p style= color:green>-</p>",
                        "0.40",
                    ],
                    [
                        "2330",
                        "台積電",
                        "20,000,000",
                        "5,000",
                        "1,200,000,000",
                        "59.50",
                        "60.50",
                        "59.00",
                        "60.00",
                        "<p style= color:red>+</p>",
                        "0.50",
                    ],
                    [
                        "1469",
                        "理隆",
                        "42,001",
                        "25",
                        "798,017",
                        "18.30",
                        "19.10",
                        "18.20",
                        "18.20",
                        "<p>X</p>",
                        "0.00",
                    ],
                    [
                        "9999",
                        "無成交測試",
                        "0",
                        "0",
                        "0",
                        "--",
                        "--",
                        "--",
                        "--",
                        " ",
                        "0.00",
                    ],
                ],
            },
        ],
    }
    mock_session = MagicMock()
    mock_response = MagicMock()
    mock_response.json.return_value = sample_json
    mock_session.request.return_value = mock_response

    client = TwseClient(session=mock_session, sleep_range=(0.0, 0.0))
    data = client.get_daily_stock_prices(date="2004-02-11")

    assert len(data) == 3
    assert data[0] == {
        "symbol": "1101",
        "date": "2004-02-11",
        "volume": 44990547,
        "value": 875661311,
        "open": 19.9,
        "high": 19.9,
        "low": 19.1,
        "close": 19.3,
        "price_change": -0.4,
        "transaction": 5708,
    }
    assert data[1]["symbol"] == "2330"
    assert data[1]["price_change"] == 0.5
    assert data[2]["symbol"] == "1469"
    assert data[2]["price_change"] == 0.0


def test_twse_get_daily_market_summary_and_taiex_ohlc():
    """驗證 TwseClient 的 MI_INDEX 指數／大盤統計解析與 TAIEX/MI_5MINS_HIST 加權指數 OHLC 解析。"""
    sample_mi_index = {
        "stat": "OK",
        "date": "20261224",
        "tables": [
            {
                "title": "115年12月24日 價格指數(臺灣證券交易所)",
                "fields": ["指數", "收盤指數", "漲跌(+/-)", "漲跌點數", "漲跌百分比(%)", "特殊處理註記"],
                "data": [
                    ["發行量加權股價指數", "38,040.02", "<p style ='color:red'>+</p>", "768.89", "2.06", ""]
                ],
            },
            {
                "title": "報酬指數(跨市場)",
                "fields": ["報酬指數", "收盤指數", "漲跌(+/-)", "漲跌點數", "漲跌百分比(%)", "特殊處理註記"],
                "data": [
                    ["臺灣生技報酬指數", "4,861.35", "<p style ='color:green'>-</p>", "20.00", "-0.41", ""]
                ],
            },
            {
                "title": "115年12月24日 大盤統計資訊",
                "fields": ["成交統計", "成交金額(元)", "成交股數(股)", "成交筆數"],
                "data": [
                    ["1.一般股票", "543,784,363,980", "3,480,357,971", "2,301,708"],
                    ["證券合計(1+6+14+15)", "545,221,015,729", "3,491,141,835", "2,308,921"],
                    ["總計(1~15)", "588,294,518,817", "7,991,929,712", "2,868,682"],
                ],
            },
            {
                "title": "漲跌證券數合計",
                "fields": ["類型", "整體市場", "股票"],
                "data": [
                    ["上漲(漲停)", "5,024(48)", "651(18)"],
                    ["下跌(跌停)", "4,695(139)", "321(1)"],
                    ["持平", "798", "105"],
                    ["未成交", "29,203", "7"],
                    ["無比價", "2,935", "7"],
                ],
            },
        ],
    }
    sample_taiex_hist = {
        "stat": "OK",
        "data": [
            ["115/12/24", "37,500.00", "38,100.00", "37,450.00", "38,040.02"]
        ],
    }
    mock_session = MagicMock()
    resp_mi = MagicMock()
    resp_mi.json.return_value = sample_mi_index
    resp_taiex = MagicMock()
    resp_taiex.json.return_value = sample_taiex_hist
    mock_session.request.side_effect = [resp_mi, resp_taiex]

    client = TwseClient(session=mock_session, sleep_range=(0.0, 0.0))
    summary = client.get_daily_market_summary(date="2026-12-24")

    assert len(summary["indices"]) == 2
    assert summary["indices"][0] == {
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
    }
    assert summary["indices"][1]["index_type"] == "return"
    assert summary["indices"][1]["category"] == "CROSS_MARKET"
    assert summary["indices"][1]["change"] == -20.0

    assert len(summary["statistics"]) == 1
    stat = summary["statistics"][0]
    assert stat["exchange"] == "TWSE"
    assert stat["total_value"] == 588294518817
    assert stat["stock_value"] == 545221015729
    assert stat["up_count"] == 651
    assert stat["limit_up_count"] == 18
    assert stat["down_count"] == 321
    assert stat["limit_down_count"] == 1
    assert stat["market_up_count"] == 5024
    assert stat["market_limit_up_count"] == 48
    assert stat["no_comparison_count"] == 7

    taiex_rows = client.get_taiex_ohlc(date="2026-12-24")
    assert taiex_rows == [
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
            "change": None,
            "change_pct": None,
        }
    ]


def test_twse_get_sector_indices_ohlc_skips_0900_and_normalizes_aliases():
    """驗證 TwseClient.get_sector_indices_ohlc() 略過 09:00:00 前日基準列、聚合 OHLC 並正規化 4 個別名。"""
    sample_5s = {
        "stat": "OK",
        "fields": [
            "時間",
            "發行量加權股價指數",
            "未含金融保險股指數",
            "電子類指數",
        ],
        "data": [
            ["09:00:00", "37,271.13", "32,000.00", "1,500.00"],  # 前日收盤基準，應略過不納入 OHLC
            ["09:00:05", "37,460.48", "32,100.00", "1,510.00"],
            ["10:30:00", "38,215.63", "32,500.00", "1,550.00"],
            ["11:15:00", "37,460.48", "32,050.00", "1,505.00"],
            ["13:30:00", "38,040.02", "32,400.00", "1,540.00"],
        ],
    }
    mock_session = MagicMock()
    mock_resp = MagicMock()
    mock_resp.json.return_value = sample_5s
    mock_session.request.return_value = mock_resp

    client = TwseClient(session=mock_session, sleep_range=(0.0, 0.0))
    rows = client.get_sector_indices_ohlc(date="2026-12-24")

    assert len(rows) == 3
    assert rows[0] == {
        "exchange": "TWSE",
        "index_type": "price",
        "category": "TWSE",
        "name": "發行量加權股價指數",
        "date": "2026-12-24",
        "open": 37460.48,
        "high": 38215.63,
        "low": 37460.48,
        "close": 38040.02,
        "change": 768.89,
        "change_pct": 2.06,
    }
    assert rows[1]["name"] == "未含金融指數"
    assert rows[2]["name"] == "電子工業類指數"
    assert rows[2]["open"] == 1510.0
    assert rows[2]["high"] == 1550.0
    assert rows[2]["low"] == 1505.0
    assert rows[2]["close"] == 1540.0


def test_twse_get_holiday_schedule_distinguishes_open_notices_from_holidays():
    """驗證 TwseClient.get_holiday_schedule() 正確區分休市日、僅交割日與開始／最後交易日。"""
    sample_json = {
        "stat": "ok",
        "data": [
            ["2026-01-01", "中華民國開國紀念日", "依規定放假1日。"],
            ["2026-01-02", "國曆新年開始交易日", "國曆新年開始交易。"],
            ["2026-02-11", "農曆春節前最後交易日", "農曆春節前最後交易。\r\n"],
            ["2026-02-12", "市場無交易，僅辦理結算交割作業", ""],
        ],
    }
    mock_session = MagicMock()
    mock_resp = MagicMock()
    mock_resp.json.return_value = sample_json
    mock_session.request.return_value = mock_resp

    client = TwseClient(session=mock_session, sleep_range=(0.0, 0.0))
    rows = client.get_holiday_schedule(year=2026)

    assert rows == [
        {
            "date": "2026-01-01",
            "name": "中華民國開國紀念日",
            "description": "依規定放假1日。",
            "is_trading_day": False,
        },
        {
            "date": "2026-01-02",
            "name": "國曆新年開始交易日",
            "description": "國曆新年開始交易。",
            "is_trading_day": True,
        },
        {
            "date": "2026-02-11",
            "name": "農曆春節前最後交易日",
            "description": "農曆春節前最後交易。",
            "is_trading_day": True,
        },
        {
            "date": "2026-02-12",
            "name": "市場無交易，僅辦理結算交割作業",
            "description": None,
            "is_trading_day": False,
        },
    ]


def test_twse_get_institutional_investors_returns_cleaned_list_of_dicts():
    """驗證 TwseClient.get_institutional_investors() 正確回傳三大法人明細 list[dict] (排除小計/合計)。"""
    sample_json = {
        "stat": "OK",
        "date": "20261106",
        "data": [
            [
                "00632R",
                "元大台灣50反1   ",
                "11,931,500",
                "11,159,000",
                "772,500",
                "0",
                "0",
                "0",
                "0",
                "0",
                "0",
                "197,929,503",  # row[11] 自營商買賣超合計 (應略過)
                "6,766,000",
                "7,539,000",
                "-773,000",
                "238,122,026",
                "39,419,523",
                "198,702,503",
                "198,702,003",  # row[18] 三大法人買賣超合計 (應略過)
            ]
        ],
    }
    mock_session = MagicMock()
    mock_response = MagicMock()
    mock_response.json.return_value = sample_json
    mock_session.request.return_value = mock_response

    client = TwseClient(session=mock_session, sleep_range=(0.0, 0.0))
    data = client.get_institutional_investors(date="2026-11-06")

    assert isinstance(data, list)
    assert len(data) == 1
    assert data[0] == {
        "symbol": "00632R",
        "name": "元大台灣50反1",
        "date": "2026-11-06",
        "foreign_buy": 11931500,
        "foreign_sell": 11159000,
        "foreign_dealer_buy": 0,
        "foreign_dealer_sell": 0,
        "trust_buy": 0,
        "trust_sell": 0,
        "dealer_self_buy": 6766000,
        "dealer_self_sell": 7539000,
        "dealer_hedge_buy": 238122026,
        "dealer_hedge_sell": 39419523,
    }


def test_twse_get_margin_trading_merges_margin_and_sbl_in_shares():
    """
    驗證 TwseClient.get_margin_trading()：
    1. 正確解析 MI_MARGN (tables[1]['data']，張轉股 * 1000) 與 TWT93U (data，單位為股)
    2. 涵蓋 2026-11-13 TPK-KY (3673) 驗證案例 (融資餘額 15,831 張、融券餘額 118 張、借券賣出餘額 24,067 張 -> 統一轉為股)
    3. 支援 Outer Join (僅出現在 TWT93U 的標的) 並過濾 '合計' 彙總列與休市空資料
    """
    sample_mi_margn = {
        "stat": "OK",
        "date": "20261113",
        "tables": [
            {"title": "信用交易統計", "data": []},
            {
                "title": "融資融券彙總",
                "data": [
                    [
                        "3673  ",
                        "TPK-KY ",
                        "512",       # [2] 融資買進(張)
                        "630",       # [3] 融資賣出(張)
                        "10",        # [4] 融資現金償還(張)
                        "15,959",    # [5] 融資前日餘額(張)
                        "15,831",    # [6] 融資今日餘額(張) -> 15,831,000 股
                        "101,665",   # [7] 融資限額(張)
                        "25",        # [8] 融券買進(張)
                        "18",        # [9] 融券賣出(張)
                        "0",         # [10] 融券現券償還(張)
                        "125",       # [11] 融券前日餘額(張)
                        "118",       # [12] 融券今日餘額(張) -> 118,000 股
                        "101,665",   # [13] 融券限額(張)
                        "5",         # [14] 資券互抵(張)
                        "",          # [15] 註記
                    ]
                ],
            },
        ],
    }
    sample_twt93u = {
        "stat": "OK",
        "date": "20261113",
        "data": [
            [
                "3673",
                "TPK-KY",
                "125,000",     # [2] 融券前日餘額(股)
                "18,000",      # [3] 融券賣出(股)
                "25,000",      # [4] 融券買進(股)
                "0",           # [5] 融券現券(股)
                "118,000",     # [6] 融券今日餘額(股)
                "101,665,000", # [7] 融券限額(股)
                "24,100,000",  # [8] 借券賣出前日餘額(股)
                "167,000",     # [9] 借券賣出當日賣出(股)
                "200,000",     # [10] 借券賣出當日還券(股)
                "-",           # [11] 借券賣出當日調整(股) -> 0
                "24,067,000",  # [12] 借券賣出當日餘額(股)
                "40,666,000",  # [13] 借券賣出次一營業日可限額(股)
                "",            # [14] 備註
            ],
            [
                "0056",
                "元大高股息",
                "0",
                "0",
                "0",
                "0",
                "0",
                "0",
                "5,000,000",
                "100,000",
                "50,000",
                "0",
                "5,050,000",
                "10,000,000",
                "",
            ],
            [
                "合計",
                "",
                "125,000",
                "18,000",
                "25,000",
                "0",
                "118,000",
                "101,665,000",
                "29,100,000",
                "267,000",
                "250,000",
                "0",
                "29,117,000",
                "50,666,000",
                "",
            ],
        ],
    }

    mock_session = MagicMock()
    resp_margin = MagicMock()
    resp_margin.json.return_value = sample_mi_margn
    resp_sbl = MagicMock()
    resp_sbl.json.return_value = sample_twt93u
    mock_session.request.side_effect = [resp_margin, resp_sbl]

    client = TwseClient(session=mock_session, sleep_range=(0.0, 0.0))
    data = client.get_margin_trading(date="2026-11-13")

    assert len(data) == 2
    assert data[0] == {
        "symbol": "3673",
        "name": "TPK-KY",
        "date": "2026-11-13",
        "margin_buy": 512000,
        "margin_sell": 630000,
        "margin_cash_repay": 10000,
        "margin_prev_balance": 15959000,
        "margin_balance": 15831000,
        "margin_limit": 101665000,
        "short_buy": 25000,
        "short_sell": 18000,
        "short_stock_repay": 0,
        "short_prev_balance": 125000,
        "short_balance": 118000,
        "short_limit": 101665000,
        "offset": 5000,
        "sbl_prev_balance": 24100000,
        "sbl_sell": 167000,
        "sbl_repay": 200000,
        "sbl_adjust": 0,
        "sbl_balance": 24067000,
        "sbl_limit": 40666000,
    }
    # 0056 僅出現在 TWT93U (Outer Join 補齊)
    assert data[1]["symbol"] == "0056"
    assert data[1]["margin_balance"] == 0
    assert data[1]["sbl_balance"] == 5050000

    # 休市空資料應安全回傳空清單
    resp_closed = MagicMock()
    resp_closed.json.return_value = {"stat": "很抱歉，沒有符合條件的資料!"}
    mock_session.request.side_effect = [resp_closed, resp_closed]
    assert client.get_margin_trading(date="2026-11-14") == []


def test_twse_get_exright_announcements_and_stock_dividend():
    """
    驗證 TwseClient.get_exright_announcements() 與 get_stock_dividend()：
    1. 正確將民國中文日期 ('115年11月20日', '115年07月01日') 轉為 ISO 格式 ('2026-11-20', '2026-07-01')
    2. 預告表中若現金股利為 HTML '<p ...>待公告實際收益分配金額</p>' 能安全轉為 None
    3. 結果表正確轉換價格與權息值並支援 start_date / end_date 查詢
    """
    sample_twt48u = {
        "stat": "OK",
        "data": [
            [
                "115年12月02日",
                "00406A",
                "主動中信台灣收益",
                "息",
                "0.00000000",
                "0.00000000",
                "0.00000000",
                "<p style= text-align:center;>待公告實際收益分配金額</p>",
                "00406A,20261202",
                "",
                "",
                "0.00",
                "",
            ],
            [
                "115年11月20日",
                "0051",
                "元大中型100",
                "息",
                "0.00000000",
                "0.00000000",
                "0.00000000",
                "4.50000000",
                "0051,20261120",
                ",4.50000000,0.00000000,0.00000000,0.00000000",
                "115年11月20日",
                "104.73",
                "N/A",
            ],
        ],
    }
    sample_twt49u = {
        "stat": "OK",
        "data": [
            [
                "115年07月01日",
                "1101",
                "台泥",
                "24.05",
                "23.25",
                "0.800000",
                "息",
                "25.55",
                "20.95",
                "23.25",
                "23.25",
                "1101,20260701",
                "115年第3季",
                "31.24",
                "0.63",
            ]
        ],
    }

    mock_session = MagicMock()
    resp_48u = MagicMock()
    resp_48u.json.return_value = sample_twt48u
    resp_49u = MagicMock()
    resp_49u.json.return_value = sample_twt49u
    mock_session.request.side_effect = [resp_48u, resp_49u]

    client = TwseClient(session=mock_session, sleep_range=(0.0, 0.0))

    announcements = client.get_exright_announcements()
    assert len(announcements) == 2
    assert announcements[0] == {
        "symbol": "00406A",
        "name": "主動中信台灣收益",
        "date": "2026-12-02",
        "ex_type": "息",
        "stock_dividend_ratio": 0.0,
        "cash_increase_ratio": 0.0,
        "subscription_price": 0.0,
        "cash_dividend": None,
    }
    assert announcements[1]["symbol"] == "0051"
    assert announcements[1]["date"] == "2026-11-20"
    assert announcements[1]["cash_dividend"] == 4.5

    results = client.get_stock_dividend(start_date="2026-07-01")
    assert len(results) == 1
    assert results[0] == {
        "symbol": "1101",
        "name": "台泥",
        "date": "2026-07-01",
        "ex_type": "息",
        "before_close": 24.05,
        "reference_price": 23.25,
        "right_and_dividend_value": 0.8,
        "limit_up": 25.55,
        "limit_down": 20.95,
        "opening_reference_price": 23.25,
        "ex_dividend_reference_price": 23.25,
    }


def test_twse_client_error_handler_invalid_params_and_retries():
    """驗證 TwseClient 的參數檢查與 HTTP 失敗重試 (Error Handler) 行為。"""
    mock_session = MagicMock()
    mock_session.headers = {}
    mock_session.request.side_effect = RuntimeError("Connection timeout")

    client = TwseClient(session=mock_session, sleep_range=(0.0, 0.0), max_retries=3)

    # 1. 非法 market 參數應拋出 ValueError
    with pytest.raises(ValueError):
        client.get_list(market="invalid_market")  # type: ignore[arg-type]

    # 2. 非 ISO 格式 (YYYY-MM-DD) 的 date 或空 symbol 應拋出 ValueError
    with pytest.raises(ValueError):
        client.get_stock_price(symbol="2330", date="2026/10/28")
    with pytest.raises(ValueError):
        client.get_stock_price(symbol="2330", date="20261028")
    with pytest.raises(ValueError):
        client.get_stock_price(symbol="   ", date="2026-10-28")
    with pytest.raises(ValueError):
        client.get_daily_stock_prices(date="2004/02/11")
    with pytest.raises(ValueError):
        client.get_market_indices(date="2026/12/24")
    with pytest.raises(ValueError):
        client.get_taiex_ohlc(date="20261201")
    with pytest.raises(ValueError):
        client.get_sector_indices_ohlc(date="2026/12/24")
    with pytest.raises(ValueError):
        client.get_market_statistics(date="2026/12/24")
    with pytest.raises(ValueError):
        client.get_institutional_investors(date="2026/11/06")
    with pytest.raises(ValueError):
        client.get_margin_trading(date="2026/11/13")
    with pytest.raises(ValueError):
        client.get_stock_dividend(start_date="2026-07-10", end_date="2026-07-01")
    with pytest.raises(ValueError):
        client.get_holiday_schedule(year=1800)

    # 3. 連線錯誤應重試 max_retries (3) 次後拋出例外
    with pytest.raises(RuntimeError, match="Connection timeout"):
        client.get_stock_price(symbol="2330", date="2026-10-28")

    assert mock_session.request.call_count == 3
