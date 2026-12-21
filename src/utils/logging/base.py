"""Pipeline Log 系統底層建構工具、時區感知 Formatter 與 Handler 管理。"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone, tzinfo
import logging
from pathlib import Path
import re
import sys
from typing import Any, Mapping, Sequence
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .logger import (
    DATE_DIR_FORMAT,
    DEFAULT_ERROR_LOG_FILENAME,
    DEFAULT_LOG_DIR,
    DEFAULT_TIMEZONE,
    LOG_FORMAT_MODE,
    NOISY_LOGGER_LEVEL,
    NOISY_LOGGERS,
    TIMESTAMP_FORMAT,
)

_INVALID_PIPELINE_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def get_timezone(tz_name: str = DEFAULT_TIMEZONE) -> tzinfo:
    """取得目標時區；若環境缺少時區資料庫（如未裝 tzdata 的 Windows）則 fallback 為 UTC+8。"""
    try:
        return ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, KeyError):
        return timezone(timedelta(hours=8))


def normalize_log_level(level: str | int) -> int:
    """將字串或整數日誌等級轉換為標準 logging 等級數值。"""
    if isinstance(level, bool):
        raise ValueError(f"Invalid log level: {level!r}")

    if isinstance(level, int):
        return level

    if isinstance(level, str):
        upper = level.strip().upper()
        level_map = logging.getLevelNamesMapping()
        if upper in level_map:
            return level_map[upper]

    raise ValueError(f"Invalid log level: {level!r}")


def sanitize_pipeline_name(pipeline: str) -> str:
    """驗證並清理 pipeline 名稱，避免產生不合法檔名或路徑穿越。"""
    cleaned = pipeline.strip()
    if not cleaned:
        raise ValueError("pipeline name must not be empty")
    if ".." in cleaned or _INVALID_PIPELINE_CHARS.search(cleaned):
        raise ValueError(
            f"pipeline name contains invalid path characters: {pipeline!r}"
        )
    return cleaned


def format_context_value(value: Any) -> str:
    """將單一 context 值格式化為純文字；若含空白、引號或為空字串則以雙引號包覆。"""
    text = str(value)
    if text == "" or any(ch.isspace() for ch in text) or '"' in text:
        escaped = text.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return text


def format_context(context: Mapping[str, Any] | None) -> str:
    """將 context 字典序列化為 `key=value` 空白分隔字串。"""
    if not context:
        return ""
    return " ".join(
        f"{key}={format_context_value(val)}" for key, val in context.items()
    )


class BasePipelineFormatter(logging.Formatter, ABC):
    """Pipeline Formatter 抽象基底類別（預留未來擴充 JsonFormatter）。"""

    def __init__(self, tz_name: str = DEFAULT_TIMEZONE) -> None:
        super().__init__()
        self.tz: tzinfo = get_timezone(tz_name)

    def format_timestamp(self, record: logging.LogRecord) -> str:
        """將 LogRecord 時間戳轉換為指定時區且精確至毫秒的字串。"""
        dt = datetime.fromtimestamp(record.created, tz=self.tz)
        ms = dt.microsecond // 1000
        return f"{dt.strftime(TIMESTAMP_FORMAT)}.{ms:03d}"

    @abstractmethod
    def format(self, record: logging.LogRecord) -> str:
        """將 LogRecord 格式化為最終輸出字串。"""


class PipelineTextFormatter(BasePipelineFormatter):
    """高可讀性純文字 Formatter。

    輸出範例：
    2026-12-20 14:30:05.123 | INFO  | tw_stock_price | stage=EXTRACT | 開始抓取收盤行情 target_date=2026-12-20
    """

    def format(self, record: logging.LogRecord) -> str:
        timestamp = self.format_timestamp(record)
        level = f"{record.levelname:<5}"
        pipeline = getattr(record, "pipeline", record.name)
        stage = getattr(record, "stage", None)
        context = getattr(record, "context", None)

        parts: list[str] = [timestamp, level, str(pipeline)]
        if stage:
            parts.append(f"stage={stage}")

        message = record.getMessage()
        context_str = format_context(context)
        if context_str:
            message = f"{message} {context_str}" if message else context_str
        parts.append(message)

        line = " | ".join(parts)

        if record.exc_info:
            exc_text = self.formatException(record.exc_info)
            line = f"{line}\n{exc_text}"
        elif record.exc_text:
            line = f"{line}\n{record.exc_text}"

        if record.stack_info:
            stack_text = self.formatStack(record.stack_info)
            line = f"{line}\n{stack_text}"

        return line


def build_formatter(
    mode: str = LOG_FORMAT_MODE,
    tz_name: str = DEFAULT_TIMEZONE,
) -> BasePipelineFormatter:
    """依格式模式建立對應 Formatter（目前支援 'text'，預留 'json' 擴充點）。"""
    normalized = mode.strip().lower()
    if normalized == "text":
        return PipelineTextFormatter(tz_name=tz_name)
    if normalized == "json":
        raise NotImplementedError("JSON log format mode is not implemented yet.")
    raise ValueError(f"Unsupported log format mode: {mode!r}")


def resolve_log_paths(
    pipeline: str,
    log_dir: str | Path | None = None,
    *,
    now: datetime | None = None,
    tz_name: str = DEFAULT_TIMEZONE,
    error_filename: str = DEFAULT_ERROR_LOG_FILENAME,
) -> tuple[Path, Path]:
    """解析當日 Pipeline 日誌與集中錯誤檔路徑，並自動建立日期目錄。"""
    safe_pipeline = sanitize_pipeline_name(pipeline)
    tz = get_timezone(tz_name)
    current = now.astimezone(tz) if now is not None else datetime.now(tz)
    date_folder = current.strftime(DATE_DIR_FORMAT)

    base_dir = Path(log_dir) if log_dir is not None else DEFAULT_LOG_DIR
    daily_dir = base_dir / date_folder
    daily_dir.mkdir(parents=True, exist_ok=True)

    return daily_dir / f"{safe_pipeline}.log", daily_dir / error_filename


def suppress_noisy_loggers(
    loggers: Sequence[str] = NOISY_LOGGERS,
    level: int = NOISY_LOGGER_LEVEL,
) -> None:
    """將常見第三方雜訊套件的 Logger 降噪至指定等級（預設 WARNING）。"""
    for logger_name in loggers:
        logging.getLogger(logger_name).setLevel(level)


def create_file_handler(
    path: Path,
    *,
    level: int,
    formatter: logging.Formatter,
    delay: bool = False,
) -> logging.FileHandler:
    """建立 UTF-8 附加模式的 FileHandler。"""
    handler = logging.FileHandler(
        filename=path,
        mode="a",
        encoding="utf-8",
        delay=delay,
    )
    handler.setLevel(level)
    handler.setFormatter(formatter)
    return handler


def create_console_handler(
    *,
    level: int,
    formatter: logging.Formatter,
    stream: Any = None,
) -> logging.StreamHandler[Any]:
    """建立輸出至終端機的 StreamHandler。"""
    handler: logging.StreamHandler[Any] = logging.StreamHandler(
        stream=stream if stream is not None else sys.stdout
    )
    handler.setLevel(level)
    handler.setFormatter(formatter)
    return handler


def close_logger_handlers(logger: logging.Logger) -> None:
    """安全關閉並移除 Logger 上所有已註冊的 Handler（避免 Windows 檔案鎖定）。"""
    for handler in list(logger.handlers):
        try:
            handler.flush()
        finally:
            handler.close()
            logger.removeHandler(handler)


def configure_logger(
    logger_name: str,
    pipeline: str,
    *,
    level: str | int,
    log_dir: str | Path | None = None,
    enable_console: bool = True,
    enable_error_file: bool = True,
    format_mode: str = LOG_FORMAT_MODE,
    tz_name: str = DEFAULT_TIMEZONE,
    now: datetime | None = None,
) -> tuple[logging.Logger, Path, Path | None]:
    """建構並註冊隔離的 Logger 與對應 Handlers（防重複綁定、關閉向上冒泡、套用降噪）。"""
    numeric_level = normalize_log_level(level)
    pipeline_log_path, error_log_path = resolve_log_paths(
        pipeline=pipeline,
        log_dir=log_dir,
        now=now,
        tz_name=tz_name,
    )
    formatter = build_formatter(mode=format_mode, tz_name=tz_name)

    logger = logging.getLogger(logger_name)
    logger.setLevel(numeric_level)
    logger.propagate = False

    # 防重複綁定：若同名稱 Logger 曾註冊過 Handler，先安全關閉與清除
    close_logger_handlers(logger)

    logger.addHandler(
        create_file_handler(
            pipeline_log_path,
            level=numeric_level,
            formatter=formatter,
            delay=False,
        )
    )

    registered_error_path: Path | None = None
    if enable_error_file:
        logger.addHandler(
            create_file_handler(
                error_log_path,
                level=logging.ERROR,
                formatter=formatter,
                delay=True,
            )
        )
        registered_error_path = error_log_path

    if enable_console:
        logger.addHandler(
            create_console_handler(
                level=numeric_level,
                formatter=formatter,
            )
        )

    suppress_noisy_loggers()

    return logger, pipeline_log_path, registered_error_path
