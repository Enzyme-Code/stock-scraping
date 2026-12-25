import re
from typing import Any, Dict, List, Optional
from bs4 import BeautifulSoup

from ..handler.base import BaseProvider
from ..handler.model import (
    ExRightAnnouncementItem,
    ExRightResultItem,
    InstitutionalInvestorItem,
    StockPriceItem,
)
from ..utils import (
    clean_text,
    format_iso_date,
    merge_margin_and_sbl,
    normalize_ex_type,
    split_symbol_name,
    to_float,
    to_int,
    to_iso_date,
)
from .model import (
    MarketLiteral,
    SECTION_TO_TYPE,
    TwseSecurityItem,
    resolve_str_modes,
)


class Base(BaseProvider):
    """TWSE 專用基底類別，負責底層 HTTP 請求與 HTML/JSON 資料解析。"""

    ISIN_URL: str = "https://isin.twse.com.tw/isin/C_public.jsp"
    STOCK_DAY_URL: str = "https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY"
    DAILY_PRICE_MI_INDEX_URL: str = (
        "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX"
    )
    INSTI_T86_URL: str = "https://www.twse.com.tw/rwd/zh/fund/T86"
    MARGIN_MI_MARGN_URL: str = "https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN"
    MARGIN_TWT93U_URL: str = "https://www.twse.com.tw/rwd/zh/marginTrading/TWT93U"
    EX_RIGHT_TWT48U_URL: str = "https://www.twse.com.tw/rwd/zh/exRight/TWT48U"
    EX_RIGHT_TWT49U_URL: str = "https://www.twse.com.tw/rwd/zh/exRight/TWT49U"

    def _fetch_isin_html(self, str_mode: int) -> str:
        """
        抓取國際證券辨識號碼一覽表 HTML：
        - str_mode=2: 本國上市證券 (twse)
        - str_mode=4: 本國上櫃證券 (tpex)
        - str_mode=5: 本國興櫃證券 (esb)
        """
        response = self._request("GET", self.ISIN_URL, params={"strMode": str_mode})
        return response.content.decode("cp950", errors="replace")

    def _parse_isin_table(
        self, html: str, str_mode: int = 2
    ) -> List[Dict[str, Any]]:
        """解析 ISIN 網頁表格並清洗為 list[dict] 格式。"""
        soup = BeautifulSoup(html, "lxml")

        results: List[Dict[str, Any]] = []
        # 興櫃 (strMode=5) 表格沒有 <td colspan=7> 分類標題列，整張表皆為股票 ('stock')
        current_type: str = "stock" if str_mode == 5 else ""

        for tr in soup.find_all("tr"):
            tds = tr.find_all("td")
            if not tds:
                continue

            # 分類標題列 (例如 <td colspan="7"><B> 股票 <B></td>)
            if len(tds) == 1 or tds[0].get("colspan"):
                section_title = clean_text(tds[0].get_text())
                current_type = SECTION_TO_TYPE.get(section_title, "")
                continue

            # 資料列共有 7 個欄位，且略過表頭列
            if len(tds) != 7:
                continue

            first_col_text = clean_text(tds[0].get_text())
            if first_col_text.startswith("有價證券代號"):
                continue

            # 若目前區塊不在定義的分類內則跳過
            if not current_type:
                continue

            symbol, name = split_symbol_name(tds[0].get_text())
            isin_code = clean_text(tds[1].get_text())
            listing_date = to_iso_date(tds[2].get_text())
            market = clean_text(tds[3].get_text())
            industry = clean_text(tds[4].get_text()) or None
            cfi_code = clean_text(tds[5].get_text())

            item = TwseSecurityItem(
                symbol=symbol,
                name=name,
                type=current_type,
                isin_code=isin_code,
                listing_date=listing_date,
                market=market,
                industry=industry,
                cfi_code=cfi_code,
            )
            results.append(item.to_dict())

        return results

    def _get_list(
        self,
        market: MarketLiteral = "all",
    ) -> List[Dict[str, Any]]:
        """依 market 抓取並解析對應的 ISIN 清單。"""
        str_modes = resolve_str_modes(market)
        results: List[Dict[str, Any]] = []

        for mode in str_modes:
            html = self._fetch_isin_html(str_mode=mode)
            items = self._parse_isin_table(html=html, str_mode=mode)
            results.extend(items)

        return results

    def _fetch_stock_price_json(self, symbol: str, query_date: str) -> Dict[str, Any]:
        """發送 GET 請求至 TWSE STOCK_DAY API 取得指定月份的個股日成交資訊 JSON。"""
        params = {
            "date": query_date,
            "stockNo": symbol,
            "response": "json",
        }
        response = self._request("GET", self.STOCK_DAY_URL, params=params)
        return response.json()

    def _parse_stock_price(
        self, data: Dict[str, Any], symbol: str
    ) -> List[Dict[str, Any]]:
        """解析 TWSE STOCK_DAY JSON 並清洗為 list[dict] 格式。"""
        if data.get("stat") != "OK":
            return []

        rows = data.get("data")
        if not isinstance(rows, list):
            return []

        results: List[Dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, list) or len(row) < 9:
                continue

            iso_date = to_iso_date(row[0])
            volume = to_int(row[1])
            value = to_int(row[2])
            open_p = to_float(row[3])
            high_p = to_float(row[4])
            low_p = to_float(row[5])
            close_p = to_float(row[6])
            change = to_float(row[7])
            transaction = to_int(row[8])

            if (
                iso_date is None
                or volume is None
                or value is None
                or open_p is None
                or high_p is None
                or low_p is None
                or close_p is None
                or change is None
                or transaction is None
            ):
                continue

            item = StockPriceItem(
                symbol=symbol,
                date=iso_date,
                volume=volume,
                value=value,
                open=open_p,
                high=high_p,
                low=low_p,
                close=close_p,
                price_change=change,
                transaction=transaction,
            )
            results.append(item.to_dict())

        return results

    def _get_stock_price(self, symbol: str, date: str) -> List[Dict[str, Any]]:
        """抓取並解析指定上市股票代號與日期（所屬月份）的個股日成交資訊。"""
        cleaned_symbol = clean_text(symbol)
        if not cleaned_symbol:
            raise ValueError("symbol cannot be empty.")

        query_date = format_iso_date(date, "%Y%m01")
        raw_json = self._fetch_stock_price_json(symbol=cleaned_symbol, query_date=query_date)
        return self._parse_stock_price(data=raw_json, symbol=cleaned_symbol)

    def _fetch_daily_stock_prices_json(self, query_date: str) -> Dict[str, Any]:
        """發送 GET 請求至 TWSE MI_INDEX API 取得指定日期全市場上市個股收盤行情 JSON。"""
        params = {
            "date": query_date,
            "type": "ALLBUT0999",
            "response": "json",
        }
        response = self._request("GET", self.DAILY_PRICE_MI_INDEX_URL, params=params)
        return response.json()

    @staticmethod
    def _parse_mi_index_change(
        sign_cell: Any, diff_cell: Any
    ) -> Optional[float]:
        """
        解析 MI_INDEX 的漲跌(+/-) (row[9]，常含 HTML 標籤如 '<p style= color:green>-</p>' 或 '<p>X</p>')
        與漲跌價差 (row[10])，合併為帶正負號的 float。
        """
        sign_text = clean_text(re.sub(r"<[^>]+>", "", str(sign_cell or "")))
        raw_diff = to_float(diff_cell)
        if raw_diff is None:
            if "X" in sign_text or "x" in sign_text:
                return 0.0
            return None

        if raw_diff == 0:
            return 0.0
        if "-" in sign_text:
            return -abs(raw_diff)
        return abs(raw_diff)

    def _parse_daily_stock_prices(
        self, data: Dict[str, Any], iso_date: str
    ) -> List[Dict[str, Any]]:
        """解析 TWSE MI_INDEX JSON（全市場每日收盤行情）並清洗為 list[dict] 格式。"""
        if data.get("stat") != "OK":
            return []

        tables = data.get("tables")
        if not isinstance(tables, list):
            return []

        rows: Optional[List[Any]] = None
        for table in tables:
            if not isinstance(table, dict):
                continue
            fields = table.get("fields")
            if (
                isinstance(fields, list)
                and "證券代號" in fields
                and "開盤價" in fields
            ):
                table_rows = table.get("data")
                if isinstance(table_rows, list):
                    rows = table_rows
                    break

        if not rows:
            return []

        results: List[Dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, list) or len(row) < 11:
                continue

            symbol = clean_text(row[0])
            volume = to_int(row[2])
            transaction = to_int(row[3])
            value = to_int(row[4])
            open_p = to_float(row[5])
            high_p = to_float(row[6])
            low_p = to_float(row[7])
            close_p = to_float(row[8])
            change = self._parse_mi_index_change(row[9], row[10])

            if (
                not symbol
                or volume is None
                or value is None
                or open_p is None
                or high_p is None
                or low_p is None
                or close_p is None
                or change is None
                or transaction is None
            ):
                continue

            item = StockPriceItem(
                symbol=symbol,
                date=iso_date,
                volume=volume,
                value=value,
                open=open_p,
                high=high_p,
                low=low_p,
                close=close_p,
                price_change=change,
                transaction=transaction,
            )
            results.append(item.to_dict())

        return results

    def _get_daily_stock_prices(self, date: str) -> List[Dict[str, Any]]:
        """抓取並解析指定交易日的全市場上市個股日成交資訊 (MI_INDEX，最早自 2004-02-11 起)。"""
        query_date = format_iso_date(date, "%Y%m%d")
        iso_date = format_iso_date(date, "%Y-%m-%d")
        raw_json = self._fetch_daily_stock_prices_json(query_date=query_date)
        return self._parse_daily_stock_prices(data=raw_json, iso_date=iso_date)

    def _fetch_institutional_investors_json(self, query_date: str) -> Dict[str, Any]:
        """發送 GET 請求至 TWSE T86 API 取得指定日期的三大法人買賣超日報 JSON。"""
        params = {
            "date": query_date,
            "selectType": "ALL",
            "response": "json",
        }
        response = self._request("GET", self.INSTI_T86_URL, params=params)
        return response.json()

    def _parse_institutional_investors(
        self, data: Dict[str, Any], iso_date: str
    ) -> List[Dict[str, Any]]:
        """
        解析 TWSE T86 JSON 並清洗為 list[dict] 格式。
        略過 row[11] (自營商合計) 與 row[18] (三大法人合計) 兩個小計/合計欄位。
        """
        if data.get("stat") != "OK":
            return []

        rows = data.get("data")
        if not isinstance(rows, list):
            return []

        results: List[Dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, list) or len(row) < 18:
                continue

            symbol = clean_text(row[0])
            name = clean_text(row[1])
            vals = [
                to_int(row[2]),   # foreign_buy
                to_int(row[3]),   # foreign_sell
                to_int(row[5]),   # foreign_dealer_buy
                to_int(row[6]),   # foreign_dealer_sell
                to_int(row[8]),   # trust_buy
                to_int(row[9]),   # trust_sell
                to_int(row[12]),  # dealer_self_buy
                to_int(row[13]),  # dealer_self_sell
                to_int(row[15]),  # dealer_hedge_buy
                to_int(row[16]),  # dealer_hedge_sell
            ]
            if not symbol or any(v is None for v in vals):
                continue

            item = InstitutionalInvestorItem(
                symbol=symbol,
                name=name,
                date=iso_date,
                foreign_buy=vals[0],          # type: ignore[arg-type]
                foreign_sell=vals[1],         # type: ignore[arg-type]
                foreign_dealer_buy=vals[2],   # type: ignore[arg-type]
                foreign_dealer_sell=vals[3],  # type: ignore[arg-type]
                trust_buy=vals[4],            # type: ignore[arg-type]
                trust_sell=vals[5],           # type: ignore[arg-type]
                dealer_self_buy=vals[6],      # type: ignore[arg-type]
                dealer_self_sell=vals[7],     # type: ignore[arg-type]
                dealer_hedge_buy=vals[8],     # type: ignore[arg-type]
                dealer_hedge_sell=vals[9],    # type: ignore[arg-type]
            )
            results.append(item.to_dict())

        return results

    def _get_institutional_investors(self, date: str) -> List[Dict[str, Any]]:
        """抓取並解析指定交易日的上市三大法人買賣超日報。"""
        query_date = format_iso_date(date, "%Y%m%d")
        iso_date = format_iso_date(date, "%Y-%m-%d")
        raw_json = self._fetch_institutional_investors_json(query_date=query_date)
        return self._parse_institutional_investors(data=raw_json, iso_date=iso_date)

    def _fetch_margin_trading_json(self, query_date: str) -> Dict[str, Any]:
        """發送 GET 請求至 TWSE MI_MARGN API 取得指定日期的融資融券彙總 JSON。"""
        params = {
            "date": query_date,
            "selectType": "ALL",
            "response": "json",
        }
        response = self._request("GET", self.MARGIN_MI_MARGN_URL, params=params)
        return response.json()

    def _fetch_sbl_json(self, query_date: str) -> Dict[str, Any]:
        """發送 GET 請求至 TWSE TWT93U API 取得指定日期的融券借券賣出餘額 JSON。"""
        params = {
            "date": query_date,
            "response": "json",
        }
        response = self._request("GET", self.MARGIN_TWT93U_URL, params=params)
        return response.json()

    def _parse_margin_table(self, data: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
        """
        解析 TWSE MI_MARGN JSON 的個股融資融券明細 (tables[1]['data'])。
        原始單位為「張」，統一乘以 1,000 換算為「股」。
        """
        if data.get("stat") != "OK":
            return {}

        tables = data.get("tables")
        if not isinstance(tables, list) or len(tables) < 2:
            return {}

        detail_table = tables[1]
        if not isinstance(detail_table, dict):
            return {}

        rows = detail_table.get("data")
        if not isinstance(rows, list):
            return {}

        margin_map: Dict[str, Dict[str, Any]] = {}
        for row in rows:
            if not isinstance(row, list) or len(row) < 15:
                continue

            symbol = clean_text(row[0])
            name = clean_text(row[1])
            if not symbol or "合計" in symbol or "總計" in symbol or "合計" in name:
                continue

            margin_map[symbol] = {
                "name": name,
                "margin_buy": to_int(row[2], multiplier=1000) or 0,
                "margin_sell": to_int(row[3], multiplier=1000) or 0,
                "margin_cash_repay": to_int(row[4], multiplier=1000) or 0,
                "margin_prev_balance": to_int(row[5], multiplier=1000) or 0,
                "margin_balance": to_int(row[6], multiplier=1000) or 0,
                "margin_limit": to_int(row[7], multiplier=1000) or 0,
                "short_buy": to_int(row[8], multiplier=1000) or 0,
                "short_sell": to_int(row[9], multiplier=1000) or 0,
                "short_stock_repay": to_int(row[10], multiplier=1000) or 0,
                "short_prev_balance": to_int(row[11], multiplier=1000) or 0,
                "short_balance": to_int(row[12], multiplier=1000) or 0,
                "short_limit": to_int(row[13], multiplier=1000) or 0,
                "offset": to_int(row[14], multiplier=1000) or 0,
            }

        return margin_map

    def _parse_sbl_table(self, data: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
        """
        解析 TWSE TWT93U JSON 的個股融券借券賣出明細 (data)。
        原始單位即為「股」，不需額外換算。
        """
        if data.get("stat") != "OK":
            return {}

        rows = data.get("data")
        if not isinstance(rows, list):
            tables = data.get("tables")
            if isinstance(tables, list) and tables and isinstance(tables[0], dict):
                rows = tables[0].get("data")
        if not isinstance(rows, list):
            return {}

        sbl_map: Dict[str, Dict[str, Any]] = {}
        for row in rows:
            if not isinstance(row, list) or len(row) < 14:
                continue

            symbol = clean_text(row[0])
            name = clean_text(row[1])
            if not symbol or "合計" in symbol or "總計" in symbol or "合計" in name:
                continue

            sbl_map[symbol] = {
                "name": name,
                "short_prev_balance": to_int(row[2]) or 0,
                "short_sell": to_int(row[3]) or 0,
                "short_buy": to_int(row[4]) or 0,
                "short_stock_repay": to_int(row[5]) or 0,
                "short_balance": to_int(row[6]) or 0,
                "short_limit": to_int(row[7]) or 0,
                "sbl_prev_balance": to_int(row[8]) or 0,
                "sbl_sell": to_int(row[9]) or 0,
                "sbl_repay": to_int(row[10]) or 0,
                "sbl_adjust": to_int(row[11]) or 0,
                "sbl_balance": to_int(row[12]) or 0,
                "sbl_limit": to_int(row[13]) or 0,
            }

        return sbl_map

    def _get_margin_trading(self, date: str) -> List[Dict[str, Any]]:
        """抓取並合併指定交易日的上市融資融券 (MI_MARGN) 與借券賣出 (TWT93U) 明細。"""
        query_date = format_iso_date(date, "%Y%m%d")
        iso_date = format_iso_date(date, "%Y-%m-%d")

        margin_json = self._fetch_margin_trading_json(query_date=query_date)
        sbl_json = self._fetch_sbl_json(query_date=query_date)

        margin_map = self._parse_margin_table(data=margin_json)
        sbl_map = self._parse_sbl_table(data=sbl_json)

        return merge_margin_and_sbl(
            margin_map=margin_map,
            sbl_map=sbl_map,
            iso_date=iso_date,
        )

    def _fetch_exright_announcements_json(self) -> Dict[str, Any]:
        """發送 GET 請求至 TWSE TWT48U API 取得除權除息預告表 JSON。"""
        response = self._request(
            "GET", self.EX_RIGHT_TWT48U_URL, params={"response": "json"}
        )
        return response.json()

    def _parse_exright_announcements(
        self, data: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        """解析 TWSE TWT48U 除權除息預告表 JSON 並清洗為 list[dict] 格式。"""
        if data.get("stat") != "OK":
            return []

        rows = data.get("data")
        if not isinstance(rows, list):
            return []

        results: List[Dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, list) or len(row) < 8:
                continue

            iso_date = to_iso_date(row[0])
            symbol = clean_text(row[1])
            name = clean_text(row[2])
            ex_type = normalize_ex_type(row[3])
            if not iso_date or not symbol:
                continue

            item = ExRightAnnouncementItem(
                symbol=symbol,
                name=name,
                date=iso_date,
                ex_type=ex_type,
                stock_dividend_ratio=to_float(row[4]),
                cash_increase_ratio=to_float(row[5]),
                subscription_price=to_float(row[6]),
                cash_dividend=to_float(row[7]),
            )
            results.append(item.to_dict())

        return results

    def _get_exright_announcements(self) -> List[Dict[str, Any]]:
        """抓取並解析上市除權除息預告表 (TWT48U)。"""
        raw_json = self._fetch_exright_announcements_json()
        return self._parse_exright_announcements(data=raw_json)

    def _fetch_stock_dividend_json(
        self, start_date: str, end_date: str
    ) -> Dict[str, Any]:
        """發送 GET 請求至 TWSE TWT49U API 取得指定日期區間的除權除息計算結果表 JSON。"""
        params = {
            "startDate": start_date,
            "endDate": end_date,
            "response": "json",
        }
        response = self._request("GET", self.EX_RIGHT_TWT49U_URL, params=params)
        return response.json()

    def _parse_stock_dividend(
        self, data: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        """解析 TWSE TWT49U 除權除息計算結果表 JSON 並清洗為 list[dict] 格式。"""
        if data.get("stat") != "OK":
            return []

        rows = data.get("data")
        if not isinstance(rows, list):
            return []

        results: List[Dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, list) or len(row) < 11:
                continue

            iso_date = to_iso_date(row[0])
            symbol = clean_text(row[1])
            name = clean_text(row[2])
            before_close = to_float(row[3])
            reference_price = to_float(row[4])
            right_and_dividend_value = to_float(row[5])
            ex_type = normalize_ex_type(row[6])
            limit_up = to_float(row[7])
            limit_down = to_float(row[8])
            opening_reference_price = to_float(row[9])
            ex_dividend_reference_price = to_float(row[10])

            if (
                not iso_date
                or not symbol
                or before_close is None
                or reference_price is None
                or right_and_dividend_value is None
                or limit_up is None
                or limit_down is None
                or opening_reference_price is None
                or ex_dividend_reference_price is None
            ):
                continue

            item = ExRightResultItem(
                symbol=symbol,
                name=name,
                date=iso_date,
                ex_type=ex_type,
                before_close=before_close,
                reference_price=reference_price,
                right_and_dividend_value=right_and_dividend_value,
                limit_up=limit_up,
                limit_down=limit_down,
                opening_reference_price=opening_reference_price,
                ex_dividend_reference_price=ex_dividend_reference_price,
            )
            results.append(item.to_dict())

        return results

    def _get_stock_dividend(
        self, start_date: str, end_date: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """抓取並解析指定日期區間的上市除權除息計算結果表 (TWT49U)。"""
        target_end = end_date if end_date is not None else start_date
        q_start = format_iso_date(start_date, "%Y%m%d")
        q_end = format_iso_date(target_end, "%Y%m%d")
        if q_start > q_end:
            raise ValueError(
                f"start_date '{start_date}' cannot be later than end_date '{target_end}'."
            )

        raw_json = self._fetch_stock_dividend_json(
            start_date=q_start, end_date=q_end
        )
        return self._parse_stock_dividend(data=raw_json)
