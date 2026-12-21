"""Pipeline 專用 Log 系統的常數與預設設定。"""

import logging
from pathlib import Path

# 預設日誌輸出根目錄
DEFAULT_LOG_DIR: Path = Path("logs")

# 預設時區（台灣時間）
DEFAULT_TIMEZONE: str = "Asia/Taipei"

# 預設日誌等級
DEFAULT_LOG_LEVEL: str = "INFO"

# 當日集中錯誤檔名
DEFAULT_ERROR_LOG_FILENAME: str = "errors.log"

# 日誌格式模式（預留未來切換 "json" 的擴充開關）
LOG_FORMAT_MODE: str = "text"

# 常見第三方雜訊套件清單（預設降噪至 WARNING）
NOISY_LOGGERS: tuple[str, ...] = (
    "urllib3",
    "httpx",
    "httpcore",
    "sqlalchemy.engine",
    "asyncio",
    "charset_normalizer",
    "curl_cffi",
)
NOISY_LOGGER_LEVEL: int = logging.WARNING

# 時間與日期資料夾格式
TIMESTAMP_FORMAT: str = "%Y-%m-%d %H:%M:%S"
DATE_DIR_FORMAT: str = "%Y-%m-%d"
