from typing import Any, Dict, List, Optional

from .base import Base
from .model import MarketLiteral


class Client(Base):
    """TWSE 證交所資料客戶端，提供對外公開的查詢端口。"""

    def get_list(
        self,
        market: MarketLiteral = "all",
    ) -> List[Dict[str, Any]]:
        """
        取得本國上市 (strMode=2)、上櫃 (strMode=4)、興櫃 (strMode=5) 有價證券清單。

        Args:
            market: 市場別篩選，預設為 'all' (同時抓取上市、上櫃、興櫃)。
                    可選值:
                    - 'all': 全部市場 (strMode=2, 4, 5)
                    - 'twse': 上市 (strMode=2)
                    - 'tpex': 上櫃 (strMode=4)
                    - 'esb': 興櫃 (strMode=5)

        Returns:
            清洗後的證券清單 list[dict]，每筆資料包含 'type' 欄位供下游 pipeline 篩選。
        """
        return self._get_list(market=market)

    def get_stock_price(self, symbol: str, date: str) -> List[Dict[str, Any]]:
        """
        取得指定上市股票於該日期所屬月份的各日成交資訊 (STOCK_DAY，最早自 2010-01-04 起)。

        Args:
            symbol: 上市股票代號，例如 '2330'。
            date: 查詢日期字串，強制使用 ISO 格式 'YYYY-MM-DD' (例如 '2026-10-28')。

        Returns:
            清洗後的個股日成交資訊 list[dict]。
        """
        return self._get_stock_price(symbol=symbol, date=date)

    def get_daily_stock_prices(self, date: str) -> List[Dict[str, Any]]:
        """
        取得指定交易日的全市場上市個股每日收盤行情 (MI_INDEX，最早自 2004-02-11 起)。

        Args:
            date: 查詢日期字串，強制使用 ISO 格式 'YYYY-MM-DD' (例如 '2026-10-28')。

        Returns:
            清洗後的當日全市場上市個股日成交資訊 list[dict]。
        """
        return self._get_daily_stock_prices(date=date)

    def get_market_indices(self, date: str) -> List[Dict[str, Any]]:
        """
        取得指定交易日的上市全市場價格指數與報酬指數收盤行情 (MI_INDEX，指數資料自 2009-01-05 起)。

        Args:
            date: 查詢日期字串，強制使用 ISO 格式 'YYYY-MM-DD' (例如 '2026-12-24')。

        Returns:
            清洗後的上市市場指數日行情 list[dict]。
        """
        return self._get_market_indices(date=date)

    def get_taiex_ohlc(self, date: str) -> List[Dict[str, Any]]:
        """
        取得指定日期所屬月份的發行量加權股價指數開高低收歷史資料 (TAIEX/MI_5MINS_HIST，最早自 1999-01-05 起)。

        Args:
            date: 查詢日期字串，強制使用 ISO 格式 'YYYY-MM-DD' (例如 '2026-12-01')。

        Returns:
            清洗後的當月加權指數開高低收 list[dict]。
        """
        return self._get_taiex_ohlc(date=date)

    def get_sector_indices_ohlc(self, date: str) -> List[Dict[str, Any]]:
        """
        從每 5 秒指數統計 (TAIEX/MI_5MINS_INDEX，最早自 2004-10-15 起) 聚合指定交易日
        全部 38 條上市指數（加權與各產業類股）的開高低收行情。

        Args:
            date: 查詢日期字串，強制使用 ISO 格式 'YYYY-MM-DD' (例如 '2026-12-24')。

        Returns:
            清洗後的當日上市類股指數開高低收 list[dict]。
        """
        return self._get_sector_indices_ohlc(date=date)

    def get_market_statistics(self, date: str) -> List[Dict[str, Any]]:
        """
        取得指定交易日的上市大盤成交統計與漲跌證券數合計 (MI_INDEX，統計自 2004-02-11 起)。

        Args:
            date: 查詢日期字串，強制使用 ISO 格式 'YYYY-MM-DD' (例如 '2026-12-24')。

        Returns:
            清洗後的當日上市大盤統計 list[dict]（休市日為空清單）。
        """
        return self._get_market_statistics(date=date)

    def get_daily_market_summary(self, date: str) -> Dict[str, List[Dict[str, Any]]]:
        """
        單次請求 MI_INDEX 同時取得當日所有上市指數收盤行情 ('indices') 與大盤成交統計／漲跌家數 ('statistics')。

        Args:
            date: 查詢日期字串，強制使用 ISO 格式 'YYYY-MM-DD' (例如 '2026-12-24')。

        Returns:
            包含 'indices' 與 'statistics' 兩組 list[dict] 的字典。
        """
        return self._get_daily_market_summary(date=date)

    def get_institutional_investors(self, date: str) -> List[Dict[str, Any]]:
        """
        取得指定日期的上市三大法人買賣超日報 (T86)。

        Args:
            date: 查詢日期字串，強制使用 ISO 格式 'YYYY-MM-DD' (例如 '2026-11-06')。

        Returns:
            清洗後的三大法人買賣超明細 list[dict]。
        """
        return self._get_institutional_investors(date=date)

    def get_margin_trading(self, date: str) -> List[Dict[str, Any]]:
        """
        取得指定日期的上市融資融券彙總 (MI_MARGN) 與融券借券賣出餘額 (TWT93U) 合併明細。

        Args:
            date: 查詢日期字串，強制使用 ISO 格式 'YYYY-MM-DD' (例如 '2026-11-13')。

        Returns:
            清洗並以代號 Outer Join 合併後的融資融券與借券賣出明細 list[dict] (單位統一為「股」)。
        """
        return self._get_margin_trading(date=date)

    def get_exright_announcements(self) -> List[Dict[str, Any]]:
        """
        取得上市除權除息預告表 (TWT48U)。

        Returns:
            清洗後的上市除權除息預告明細 list[dict]。
        """
        return self._get_exright_announcements()

    def get_stock_dividend(
        self, start_date: str, end_date: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        取得指定日期（或日期區間）的上市除權除息計算結果表 (TWT49U)。

        Args:
            start_date: 起始日期字串，強制使用 ISO 格式 'YYYY-MM-DD' (例如 '2026-07-01')。
            end_date: 結束日期字串，強制使用 ISO 格式 'YYYY-MM-DD'；若未傳入則預設與 start_date 相同。

        Returns:
            清洗後的上市除權除息計算結果明細 list[dict]。
        """
        return self._get_stock_dividend(start_date=start_date, end_date=end_date)

    def get_holiday_schedule(self, year: int) -> List[Dict[str, Any]]:
        """
        取得指定西元年度的臺灣證券交易所官方市場開休市日期表 (holidaySchedule)。

        Args:
            year: 西元年份整數，例如 2026。

        Returns:
            清洗後的開休市日期明細 list[dict]（含 is_trading_day 區分休市日與開始／最後交易日）。
        """
        return self._get_holiday_schedule(year=year)
