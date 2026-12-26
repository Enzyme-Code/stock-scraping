import re
from typing import Any, Dict, List, Optional
from bs4 import BeautifulSoup

from ..handler.base import BaseProvider
from ..handler.model import (
    ExRightAnnouncementItem,
    ExRightResultItem,
    HolidayScheduleItem,
    InstitutionalInvestorItem,
    MarketIndexPriceItem,
    MarketStatisticsItem,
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
    TAIEX_OHLC_URL: str = (
        "https://www.twse.com.tw/rwd/zh/TAIEX/MI_5MINS_HIST"
    )
    SECTOR_INDICES_5S_URL: str = (
        "https://www.twse.com.tw/rwd/zh/TAIEX/MI_5MINS_INDEX"
    )
    # 將 MI_5MINS_INDEX 歷年欄位名統一對齊 MI_INDEX 主表正式名稱，避免 info.market_indices 重複建檔
    _MI_5MINS_INDEX_NAME_ALIASES: Dict[str, str] = {
        "加權股價": "發行量加權股價指數",
        "未含金融": "未含金融指數",
        "未含金融保險股指數": "未含金融指數",
        "未含電子": "未含電子指數",
        "未含電子股指數": "未含電子指數",
        "未含金融電子股指數": "未含金融電子指數",
        "電子類": "電子工業類指數",
        "電子類指數": "電子工業類指數",
        "化學工業類": "化學類指數",
        "營造建材類": "建材營造類指數",
        "運輸類": "航運類指數",
        "觀光類": "觀光餐旅類指數",
        "觀光類指數": "觀光餐旅類指數",
        "百貨貿易類": "貿易百貨類指數",
        "百貨貿易類指數": "貿易百貨類指數",
        "其它類": "其他類指數",
    }
    INSTI_T86_URL: str = "https://www.twse.com.tw/rwd/zh/fund/T86"
    MARGIN_MI_MARGN_URL: str = "https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN"
    MARGIN_TWT93U_URL: str = "https://www.twse.com.tw/rwd/zh/marginTrading/TWT93U"
    EX_RIGHT_TWT48U_URL: str = "https://www.twse.com.tw/rwd/zh/exRight/TWT48U"
    EX_RIGHT_TWT49U_URL: str = "https://www.twse.com.tw/rwd/zh/exRight/TWT49U"
    HOLIDAY_SCHEDULE_URL: str = (
        "https://www.twse.com.tw/rwd/zh/holidaySchedule/holidaySchedule"
    )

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

    @staticmethod
    def _parse_breadth_cell(raw_val: Any) -> tuple[Optional[int], Optional[int]]:
        """解析 MI_INDEX 漲跌證券數儲存格（如 '5,024(48)' -> (5024, 48)、'798' -> (798, None)）。"""
        cleaned = clean_text(str(raw_val or ""))
        if not cleaned:
            return None, None
        match = re.match(r"^([\d,]+)(?:\s*\(\s*([\d,]+)\s*\))?$", cleaned)
        if not match:
            return to_int(cleaned), None
        main_cnt = to_int(match.group(1))
        limit_cnt = to_int(match.group(2)) if match.group(2) is not None else None
        return main_cnt, limit_cnt

    def _parse_market_indices(
        self, data: Dict[str, Any], iso_date: str
    ) -> List[Dict[str, Any]]:
        """解析 TWSE MI_INDEX JSON 中所有價格指數與報酬指數表 (tables[0..5])。"""
        if data.get("stat") != "OK":
            return []

        tables = data.get("tables")
        if not isinstance(tables, list):
            return []

        results: List[Dict[str, Any]] = []
        for table in tables:
            if not isinstance(table, dict):
                continue
            fields = table.get("fields")
            if not isinstance(fields, list) or "收盤指數" not in fields:
                continue
            rows = table.get("data")
            if not isinstance(rows, list) or not rows:
                continue

            title = clean_text(str(table.get("title") or ""))
            first_field = clean_text(str(fields[0])) if fields else ""
            index_type = (
                "return"
                if ("報酬指數" in title or "報酬指數" in first_field)
                else "price"
            )
            if "跨市場" in title:
                category = "CROSS_MARKET"
            elif "臺灣指數公司" in title:
                category = "TIP"
            else:
                category = "TWSE"

            for row in rows:
                if not isinstance(row, list) or len(row) < 4:
                    continue
                name = clean_text(row[0])
                close_val = to_float(row[1])
                if not name or close_val is None:
                    continue

                change_val = self._parse_mi_index_change(row[2], row[3])
                change_pct = to_float(row[4]) if len(row) > 4 else None

                item = MarketIndexPriceItem(
                    exchange="TWSE",
                    index_type=index_type,
                    category=category,
                    name=name,
                    date=iso_date,
                    open=None,
                    high=None,
                    low=None,
                    close=close_val,
                    change=change_val,
                    change_pct=change_pct,
                )
                results.append(item.to_dict())

        return results

    def _parse_market_statistics(
        self, data: Dict[str, Any], iso_date: str
    ) -> List[Dict[str, Any]]:
        """解析 TWSE MI_INDEX JSON 中的大盤成交統計 (tables[6]) 與漲跌證券數合計 (tables[7])。"""
        if data.get("stat") != "OK":
            return []

        tables = data.get("tables")
        if not isinstance(tables, list):
            return []

        kwargs: Dict[str, Any] = {}
        has_any_data = False

        for table in tables:
            if not isinstance(table, dict):
                continue
            fields = table.get("fields")
            rows = table.get("data")
            if not isinstance(fields, list) or not isinstance(rows, list) or not rows:
                continue

            if "成交統計" in fields:
                fallback_stock: Optional[tuple[Optional[int], Optional[int], Optional[int]]] = None
                for row in rows:
                    if not isinstance(row, list) or len(row) < 4:
                        continue
                    label = clean_text(row[0])
                    val = to_int(row[1])
                    vol = to_int(row[2])
                    tx = to_int(row[3])
                    if label.startswith("總計"):
                        kwargs["total_value"] = val
                        kwargs["total_volume"] = vol
                        kwargs["total_transactions"] = tx
                        has_any_data = True
                    elif label.startswith("證券合計"):
                        kwargs["stock_value"] = val
                        kwargs["stock_volume"] = vol
                        kwargs["stock_transactions"] = tx
                        has_any_data = True
                    elif label.startswith("1.一般股票"):
                        fallback_stock = (val, vol, tx)

                if "stock_value" not in kwargs and fallback_stock is not None:
                    kwargs["stock_value"], kwargs["stock_volume"], kwargs["stock_transactions"] = fallback_stock
                    has_any_data = True

            elif "整體市場" in fields and "股票" in fields:
                for row in rows:
                    if not isinstance(row, list) or len(row) < 3:
                        continue
                    label = clean_text(row[0])
                    mkt_main, mkt_limit = self._parse_breadth_cell(row[1])
                    stk_main, stk_limit = self._parse_breadth_cell(row[2])

                    if label.startswith("上漲"):
                        kwargs["market_up_count"] = mkt_main
                        kwargs["market_limit_up_count"] = mkt_limit
                        kwargs["up_count"] = stk_main
                        kwargs["limit_up_count"] = stk_limit
                        has_any_data = True
                    elif label.startswith("下跌"):
                        kwargs["market_down_count"] = mkt_main
                        kwargs["market_limit_down_count"] = mkt_limit
                        kwargs["down_count"] = stk_main
                        kwargs["limit_down_count"] = stk_limit
                        has_any_data = True
                    elif label.startswith("持平"):
                        kwargs["market_unchanged_count"] = mkt_main
                        kwargs["unchanged_count"] = stk_main
                        has_any_data = True
                    elif label.startswith("未成交"):
                        kwargs["market_untraded_count"] = mkt_main
                        kwargs["untraded_count"] = stk_main
                        has_any_data = True
                    elif label.startswith("無比價"):
                        kwargs["market_no_comparison_count"] = mkt_main
                        kwargs["no_comparison_count"] = stk_main
                        has_any_data = True

        if not has_any_data:
            return []

        return [MarketStatisticsItem(exchange="TWSE", date=iso_date, **kwargs).to_dict()]

    def _get_market_indices(self, date: str) -> List[Dict[str, Any]]:
        """抓取並解析指定交易日的上市全市場指數收盤行情 (MI_INDEX，指數資料自 2009-01-05 起)。"""
        query_date = format_iso_date(date, "%Y%m%d")
        iso_date = format_iso_date(date, "%Y-%m-%d")
        raw_json = self._fetch_daily_stock_prices_json(query_date=query_date)
        return self._parse_market_indices(data=raw_json, iso_date=iso_date)

    def _get_market_statistics(self, date: str) -> List[Dict[str, Any]]:
        """抓取並解析指定交易日的上市大盤成交統計與漲跌證券數合計 (MI_INDEX，統計自 2004-02-11 起)。"""
        query_date = format_iso_date(date, "%Y%m%d")
        iso_date = format_iso_date(date, "%Y-%m-%d")
        raw_json = self._fetch_daily_stock_prices_json(query_date=query_date)
        return self._parse_market_statistics(data=raw_json, iso_date=iso_date)

    def _get_daily_market_summary(self, date: str) -> Dict[str, List[Dict[str, Any]]]:
        """單次請求 MI_INDEX，同時回傳當日所有上市指數收盤行情 (indices) 與大盤統計／漲跌家數 (statistics)。"""
        query_date = format_iso_date(date, "%Y%m%d")
        iso_date = format_iso_date(date, "%Y-%m-%d")
        raw_json = self._fetch_daily_stock_prices_json(query_date=query_date)
        return {
            "indices": self._parse_market_indices(data=raw_json, iso_date=iso_date),
            "statistics": self._parse_market_statistics(data=raw_json, iso_date=iso_date),
        }

    def _fetch_taiex_ohlc_json(self, query_date: str) -> Dict[str, Any]:
        """發送 GET 請求至 TWSE TAIEX/MI_5MINS_HIST 取得指定月份的發行量加權股價指數開高低收 JSON。"""
        params = {
            "date": query_date,
            "response": "json",
        }
        response = self._request("GET", self.TAIEX_OHLC_URL, params=params)
        return response.json()

    def _parse_taiex_ohlc(self, data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """解析 TWSE TAIEX/MI_5MINS_HIST JSON 為 MarketIndexPriceItem list[dict]。"""
        if data.get("stat") != "OK":
            return []

        rows = data.get("data")
        if not isinstance(rows, list):
            return []

        results: List[Dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, list) or len(row) < 5:
                continue

            iso_date = to_iso_date(row[0])
            open_p = to_float(row[1])
            high_p = to_float(row[2])
            low_p = to_float(row[3])
            close_p = to_float(row[4])

            if (
                iso_date is None
                or open_p is None
                or high_p is None
                or low_p is None
                or close_p is None
            ):
                continue

            item = MarketIndexPriceItem(
                exchange="TWSE",
                index_type="price",
                category="TWSE",
                name="發行量加權股價指數",
                date=iso_date,
                open=open_p,
                high=high_p,
                low=low_p,
                close=close_p,
                change=None,
                change_pct=None,
            )
            results.append(item.to_dict())

        return results

    def _get_taiex_ohlc(self, date: str) -> List[Dict[str, Any]]:
        """抓取並解析指定日期所屬月份的發行量加權股價指數開高低收 (TAIEX/MI_5MINS_HIST，最早自 1999-01-05 起)。"""
        query_date = format_iso_date(date, "%Y%m01")
        raw_json = self._fetch_taiex_ohlc_json(query_date=query_date)
        return self._parse_taiex_ohlc(data=raw_json)

    def _fetch_sector_indices_5s_json(self, query_date: str) -> Dict[str, Any]:
        """發送 GET 請求至 TWSE TAIEX/MI_5MINS_INDEX 取得指定交易日的每 5 秒（早期每 1 分）類股指數 JSON。"""
        params = {
            "date": query_date,
            "response": "json",
        }
        response = self._request("GET", self.SECTOR_INDICES_5S_URL, params=params)
        return response.json()

    def _parse_sector_indices_ohlc(
        self, data: Dict[str, Any], iso_date: str
    ) -> List[Dict[str, Any]]:
        """
        從 TWSE TAIEX/MI_5MINS_INDEX 的盤中每 5 秒統計聚合全部 38 條上市指數的每日開／高／低／收：
        - 略過 '09:00' / '09:00:00'（該列為前一交易日收盤參考點，非當日開盤）
        - 將 4 個別名欄位正規化為 MI_INDEX 正式名稱，使 info.market_indices 共用同一 index_id
        """
        if data.get("stat") != "OK":
            return []

        fields = data.get("fields")
        rows = data.get("data")
        if not isinstance(fields, list) or len(fields) < 2 or not isinstance(rows, list):
            return []

        col_names: List[str] = []
        for raw_field in fields[1:]:
            cleaned = clean_text(str(raw_field))
            mapped = self._MI_5MINS_INDEX_NAME_ALIASES.get(cleaned)
            if mapped is None and cleaned.endswith("類"):
                mapped = f"{cleaned}指數"
            col_names.append(mapped or cleaned)

        num_indices = len(col_names)
        opens: List[Optional[float]] = [None] * num_indices
        highs: List[Optional[float]] = [None] * num_indices
        lows: List[Optional[float]] = [None] * num_indices
        closes: List[Optional[float]] = [None] * num_indices
        prev_closes: List[Optional[float]] = [None] * num_indices

        for row in rows:
            if not isinstance(row, list) or len(row) < 2:
                continue
            ts = clean_text(str(row[0]))
            is_baseline = ts in ("09:00", "09:00:00")
            max_idx = min(num_indices, len(row) - 1)

            for i in range(max_idx):
                val = to_float(row[i + 1])
                if val is None:
                    continue
                if is_baseline:
                    prev_closes[i] = val
                    continue
                if opens[i] is None:
                    opens[i] = val
                    highs[i] = val
                    lows[i] = val
                else:
                    if highs[i] is None or val > highs[i]:
                        highs[i] = val
                    if lows[i] is None or val < lows[i]:
                        lows[i] = val
                closes[i] = val

        results: List[Dict[str, Any]] = []
        for i, name in enumerate(col_names):
            if (
                not name
                or opens[i] is None
                or highs[i] is None
                or lows[i] is None
                or closes[i] is None
            ):
                continue

            change_val: Optional[float] = None
            change_pct: Optional[float] = None
            if prev_closes[i] is not None and prev_closes[i] != 0:
                change_val = round(closes[i] - prev_closes[i], 4)  # type: ignore[operator]
                change_pct = round((change_val / prev_closes[i]) * 100.0, 2)  # type: ignore[operator]

            item = MarketIndexPriceItem(
                exchange="TWSE",
                index_type="price",
                category="TWSE",
                name=name,
                date=iso_date,
                open=opens[i],
                high=highs[i],
                low=lows[i],
                close=closes[i],  # type: ignore[arg-type]
                change=change_val,
                change_pct=change_pct,
            )
            results.append(item.to_dict())

        return results

    def _get_sector_indices_ohlc(self, date: str) -> List[Dict[str, Any]]:
        """抓取並聚合指定交易日的全部 38 條上市指數開高低收 (TAIEX/MI_5MINS_INDEX，最早自 2004-10-15 起)。"""
        query_date = format_iso_date(date, "%Y%m%d")
        iso_date = format_iso_date(date, "%Y-%m-%d")
        raw_json = self._fetch_sector_indices_5s_json(query_date=query_date)
        return self._parse_sector_indices_ohlc(data=raw_json, iso_date=iso_date)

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

    def _fetch_holiday_schedule_json(self, year: int) -> Dict[str, Any]:
        """發送 GET 請求至 TWSE holidaySchedule API 取得指定年度市場開休市日期表 JSON。"""
        params = {
            "date": f"{year:04d}0101",
            "response": "json",
        }
        response = self._request("GET", self.HOLIDAY_SCHEDULE_URL, params=params)
        return response.json()

    @staticmethod
    def _is_trading_day_notice(name: str) -> bool:
        """判斷開休市日期表的該列是否屬於「有交易」的備註列（如開始交易日、最後交易日）。"""
        if "無交易" in name:
            return False
        return "開始交易" in name or "最後交易" in name

    def _parse_holiday_schedule(self, data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """解析 TWSE holidaySchedule JSON 並清洗為 HolidayScheduleItem list[dict]。"""
        stat = str(data.get("stat") or "").lower()
        if stat != "ok":
            return []

        rows = data.get("data")
        if not isinstance(rows, list):
            return []

        results: List[Dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, list) or len(row) < 2:
                continue

            iso_date = to_iso_date(row[0])
            name = clean_text(row[1])
            raw_desc = clean_text(row[2]) if len(row) > 2 else ""
            description = re.sub(r"\s+", " ", raw_desc) if raw_desc else None
            if not iso_date or not name:
                continue

            item = HolidayScheduleItem(
                date=iso_date,
                name=name,
                description=description,
                is_trading_day=self._is_trading_day_notice(name),
            )
            results.append(item.to_dict())

        return results

    def _get_holiday_schedule(self, year: int) -> List[Dict[str, Any]]:
        """抓取並解析指定西元年度的 TWSE 官方市場開休市日期表 (holidaySchedule)。"""
        if not isinstance(year, int) or isinstance(year, bool) or year < 1990 or year > 2100:
            raise ValueError(f"Invalid year '{year}'. Expected integer between 1990 and 2100.")
        raw_json = self._fetch_holiday_schedule_json(year=year)
        return self._parse_holiday_schedule(data=raw_json)
