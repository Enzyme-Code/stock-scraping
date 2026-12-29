from abc import ABC, abstractmethod
from contextlib import AbstractContextManager
from typing import Any, Dict, List, Mapping, Optional, Sequence, Union

QueryParams = Union[Sequence[Any], Mapping[str, Any]]


class DatabaseConnector(ABC):
    """資料庫連線器抽象基底類別。"""

    def __init__(self, config: Any) -> None:
        self.config = config

    def __enter__(self) -> "DatabaseConnector":
        self.connect()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()

    @abstractmethod
    def connect(self) -> None:
        """初始化資料庫連線或連線池。"""

    @abstractmethod
    def execute(
        self,
        query: Any,
        params: Optional[QueryParams] = None,
    ) -> List[Dict[str, Any]]:
        """執行單筆 SQL 查詢；若有結果集則以 list[dict] 回傳，否則回傳空 list。"""

    @abstractmethod
    def executemany(
        self,
        query: Any,
        params_seq: Sequence[QueryParams],
    ) -> int:
        """批次執行同一個 SQL 語句，回傳處理筆數。"""

    @abstractmethod
    def update_many(
        self,
        table: str,
        records: Sequence[Mapping[str, Any]],
        match_columns: Sequence[str],
        update_columns: Optional[Sequence[str]] = None,
        schema: Optional[str] = None,
        batch_size: Optional[int] = None,
        only_if_changed: bool = True,
        merge_jsonb_columns: Sequence[str] = (),
    ) -> int:
        """批次更新既有資料，預設跳過內容相同的資料，回傳實際更新的總筆數。"""

    @abstractmethod
    def upsert_many(
        self,
        table: str,
        records: Sequence[Mapping[str, Any]],
        conflict_columns: Sequence[str],
        update_columns: Optional[Sequence[str]] = None,
        schema: Optional[str] = None,
        batch_size: Optional[int] = None,
        only_if_changed: bool = True,
        merge_jsonb_columns: Sequence[str] = (),
    ) -> int:
        """批次新增或更新，預設跳過內容相同的資料，回傳實際新增與更新的總筆數。"""

    @abstractmethod
    def transaction(self) -> AbstractContextManager[Any]:
        """開啟資料庫交易 Context Manager（正常結束自動 commit，例外自動 rollback）。"""

    @abstractmethod
    def close(self) -> None:
        """關閉連線或連線池以釋放資源。"""

    @abstractmethod
    def is_healthy(self) -> bool:
        """檢查資料庫連線狀態是否正常。"""
