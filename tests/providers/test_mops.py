from unittest.mock import MagicMock
import pytest

from src.providers import MopsClient


def test_mops_get_company_info_filters_hidden_and_formats_dates_and_numbers():
    """驗證 MopsClient.get_company_info() 只保留 isHidden=False 欄位、轉為 ISO 日期，並將金額與股數欄位去除單位轉為數值。"""
    sample_json = {
        "code": 200,
        "message": "查詢成功",
        "result": {
            "stockId": {"isHidden": False, "value": "3673"},
            "companyName": {"isHidden": False, "value": "TPK Holding Co., Ltd."},
            "companyAbbreviation": {"isHidden": False, "value": "TPK-KY"},
            "establishDate": {"isHidden": False, "value": "2005/11/21"},
            "listingDate": {"isHidden": False, "value": "99/10/29"},
            "capitalAmount": {"isHidden": False, "value": "4,066,637,590元"},
            "commonStockPrice": {"isHidden": False, "value": "新台幣                 10.0000元"},
            "commonStockAmount": {"isHidden": False, "value": "406,663,759股（含私募0股）"},
            "specialStockAmount": {"isHidden": False, "value": "0股"},
            "note": {"isHidden": False, "value": "\u3000"},
            # isHidden=True 的欄位不應被取出
            "mops_url_2": {"isHidden": True, "value": "https://should.be.hidden"},
        },
    }
    mock_session = MagicMock()
    mock_response = MagicMock()
    mock_response.json.return_value = sample_json
    mock_session.request.return_value = mock_response

    client = MopsClient(session=mock_session, sleep_range=(0.0, 0.0))
    data = client.get_company_info(symbol="3673")

    assert isinstance(data, list)
    assert len(data) == 1
    info = data[0]
    assert info["symbol"] == "3673"
    assert info["company_name"] == "TPK Holding Co., Ltd."
    assert info["company_abbreviation"] == "TPK-KY"
    assert info["establish_date"] == "2005-11-21"
    assert info["listing_date"] == "2010-10-29"
    assert info["capital_amount"] == 4066637590
    assert info["common_stock_price"] == 10.0
    assert info["common_stock_amount"] == 406663759
    assert info["private_stock_amount"] == 0
    assert info["special_stock_amount"] == 0
    assert info["note"] is None
    assert info["mops_url_2"] is None


def test_mops_client_error_handler_retries():
    """驗證 MopsClient 發生 HTTP 錯誤時會執行重試機制並最終拋出例外。"""
    mock_session = MagicMock()
    mock_session.headers = {}
    mock_session.request.side_effect = RuntimeError("MOPS 500 error")

    client = MopsClient(session=mock_session, sleep_range=(0.0, 0.0), max_retries=3)

    with pytest.raises(RuntimeError, match="MOPS 500 error"):
        client.get_company_info(symbol="2330")

    assert mock_session.request.call_count == 3


def _build_t51sb01_html(date_header: str, rows: list[list[str]]) -> str:
    headers = [
        "公司<br>代號",
        "公司名稱",
        "公司簡稱",
        "產業類別",
        "外國企業<br>註冊地國",
        "住址",
        "營利事業<br>統一編號",
        "董事長",
        "總經理",
        "發言人",
        "成立日期",
        date_header,
        "普通股每股面額",
        "實收資本額(元)",
        "已發行普通股數或<br>TDR原發行股數",
        "私募普通股(股)",
        "特別股(股)",
        "編製財務報告類型",
        "英文簡稱",
        "公司網址",
        "公司網站內利害關係人專區網址",
        "公司網站內公司治理資訊專區網址",
    ]
    th_row = "<tr>" + "".join(f"<th class='tblHead'>{h}</th>" for h in headers) + "</tr>"
    body_rows = []
    for idx, row in enumerate(rows):
        if idx == 1:
            # 模擬 MOPS HTML 中穿插的重複表頭列
            body_rows.append(th_row)
        body_rows.append("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>")
    return f"<html><body><table>{th_row}{''.join(body_rows)}</table></body></html>"


def test_mops_get_list_parses_html_and_skips_repeated_headers():
    """驗證 MopsClient.get_list() 正確解析 ajax_t51sb01 HTML、略過重複表頭與清洗數值/日期。"""
    sii_html = _build_t51sb01_html(
        "上市日期",
        [
            [
                "1101",
                "臺灣水泥股份有限公司",
                "台泥",
                "水泥工業",
                "－",
                "台北市中山北路2段113號",
                "11913502",
                "張安平",
                "程耀輝",
                "葉毓君",
                "39/12/29",
                "51/02/09",
                "新台幣                 10.0000元",
                "77,231,817,420",
                "7,523,181,742",
                "0",
                "200,000,000",
                "合併",
                "TCC",
                "https://www.tccgroupholdings.com/tw/",
                "https://www.tccgroupholdings.com/tw/esgStakeholder.html",
                "https://www.tccgroupholdings.com/tw/ir_index.html",
            ],
            [
                "3673",
                "TPK Holding Co., Ltd.",
                "TPK-KY",
                "光電業",
                "KY 開曼群島",
                "台北市內湖區",
                "－",
                "江朝瑞",
                "謝立群",
                "劉詩亮",
                "94/11/21",
                "99/10/29",
                "無面額",
                "4,066,637,590",
                "406,663,759",
                "0",
                "0",
                "合併",
                "TPK",
                "www.tpk.com",
                "－",
                "",
            ],
        ],
    )
    mock_session = MagicMock()
    mock_response = MagicMock()
    mock_response.text = sii_html
    mock_session.request.return_value = mock_response

    client = MopsClient(session=mock_session, sleep_range=(0.0, 0.0))
    data = client.get_list(market="twse")

    assert len(data) == 2
    mock_session.request.assert_called_once_with(
        method="POST",
        url="https://mopsov.twse.com.tw/mops/web/ajax_t51sb01",
        timeout=client.timeout,
        data={
            "encodeURIComponent": "1",
            "step": "1",
            "firstin": "1",
            "TYPEK": "sii",
            "code": "",
        },
    )

    first = data[0]
    assert first["symbol"] == "1101"
    assert first["company_name"] == "臺灣水泥股份有限公司"
    assert first["company_abbreviation"] == "台泥"
    assert first["market_name"] == "上市公司"
    assert first["industry_category"] == "水泥工業"
    assert first["foreign_company_register_place"] is None
    assert first["establish_date"] == "1950-12-29"
    assert first["listing_date"] == "1962-02-09"
    assert first["otc_date"] is None
    assert first["common_stock_price"] == 10.0
    assert first["capital_amount"] == 77231817420
    assert first["common_stock_amount"] == 7523181742
    assert first["private_stock_amount"] == 0
    assert first["special_stock_amount"] == 200000000
    assert first["company_english_abbreviation"] == "TCC"
    assert first["corporate_governance_link"] == "https://www.tccgroupholdings.com/tw/ir_index.html"

    second = data[1]
    assert second["symbol"] == "3673"
    assert second["foreign_company_register_place"] == "KY 開曼群島"
    assert second["common_stock_price"] is None
    assert second["mops_url_2"] is None
    assert second["corporate_governance_link"] is None


def test_mops_get_list_all_markets_maps_date_fields_and_uses_step_1():
    """驗證 market='all' 會依序以 step=1 抓取 sii/otc/rotc/pub 並正確對應各自掛牌/公發日期欄位。"""
    market_specs = [
        ("sii", "上市日期", "1101", "listing_date", "上市公司"),
        ("otc", "上櫃日期", "1259", "otc_date", "上櫃公司"),
        ("rotc", "興櫃日期", "1260", "rotc_date", "興櫃公司"),
        ("pub", "公開發行日期", "000104", "publish_date", "公開發行公司"),
    ]
    responses = []
    for _, date_header, sym, _, _ in market_specs:
        resp = MagicMock()
        resp.text = _build_t51sb01_html(
            date_header,
            [[
                sym, f"公司{sym}", f"簡稱{sym}", "其他", "－", "台北市", "12345678",
                "董事長", "總經理", "發言人", "90/01/01", "100/05/06", "新台幣 10.0000元",
                "100,000,000", "10,000,000", "0", "0", "合併", "ENG", "www.example.com", "－", "",
            ]],
        )
        responses.append(resp)

    mock_session = MagicMock()
    mock_session.request.side_effect = responses

    client = MopsClient(session=mock_session, sleep_range=(0.0, 0.0))
    data = client.get_list(market="all")

    assert len(data) == 4
    sent_payloads = [call.kwargs["data"] for call in mock_session.request.call_args_list]
    assert [(p["TYPEK"], p["step"]) for p in sent_payloads] == [
        ("sii", "1"),
        ("otc", "1"),
        ("rotc", "1"),
        ("pub", "1"),
    ]

    for row, (_, _, sym, expected_date_field, expected_market_name) in zip(data, market_specs):
        assert row["symbol"] == sym
        assert row["market_name"] == expected_market_name
        assert row[expected_date_field] == "2011-05-06"


def test_mops_get_list_invalid_market_raises_value_error():
    """驗證 get_list 傳入不支援的 market 會拋出 ValueError。"""
    client = MopsClient(session=MagicMock(), sleep_range=(0.0, 0.0))
    with pytest.raises(ValueError, match="Invalid market"):
        client.get_list(market="invalid")  # type: ignore[arg-type]
