from typing import Any, Dict, List

from .base import Base
from .model import MopsMarketLiteral


class Client(Base):
    """MOPS 公開資訊觀測站資料客戶端，提供對外公開的查詢端口。"""

    def get_company_info(self, symbol: str) -> List[Dict[str, Any]]:
        """
        取得指定公司代號於公開資訊觀測站的基本資料 (僅包含前端顯示 isHidden=False 的欄位)。

        Args:
            symbol: 股票/公司代號字串，例如 "2330"。

        Returns:
            清洗後的公司基本資料 list[dict] (日期已轉換為 YYYY-MM-DD ISO 格式)。
        """
        return self._get_company_info(symbol=symbol)

    def get_list(
        self,
        market: MopsMarketLiteral = "all",
        code: str = "",
    ) -> List[Dict[str, Any]]:
        """
        取得公開資訊觀測站「公司基本資料查詢彙總表」(t51sb01)，一次抓取整個市場的所有公司基本資料。

        Args:
            market: 市場別篩選，預設為 'all'（依序抓取上市、上櫃、興櫃、公開發行）。
                    支援專案通用名稱 ('all', 'twse', 'tpex', 'esb', 'pub')
                    與 MOPS 原生 TYPEK 代碼 ('sii', 'otc', 'rotc', 'pub')。
            code: 產業別代碼（預設空字串 '' 代表全部產業，例如 '01' 為水泥工業）。

        Returns:
            清洗後的公司基本資料 list[dict]（欄位對齊 MopsCompanyInfo，日期為 YYYY-MM-DD ISO 格式）。
        """
        return self._get_company_list(market=market, code=code)
