from typing import Any

from .base import DatabaseConnector
from .config import PostgreConfig
from .postgres import PostgreSQLConnector


class DatabaseFactory:
    """依傳入的設定物件建立對應的資料庫連線器。"""

    @staticmethod
    def get_connector(config: Any) -> DatabaseConnector:
        """根據 Config 型別回傳對應的 DatabaseConnector 實例。"""
        if isinstance(config, PostgreConfig):
            return PostgreSQLConnector(config)

        raise ValueError(f"Unsupported database config type: {type(config).__name__}")
