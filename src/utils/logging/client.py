"""提供給各支資料 Pipeline 引用的對外 LogClient 介面。"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Mapping
import uuid

from .base import (
    close_logger_handlers,
    configure_logger,
    normalize_log_level,
    sanitize_pipeline_name,
)
from .logger import (
    DEFAULT_LOG_LEVEL,
    DEFAULT_TIMEZONE,
    LOG_FORMAT_MODE,
)


class LogClient:
    """Pipeline 專用輕量級日誌客戶端。

    每個實例皆綁定獨立的內部 Logger，確保同行程內重複初始化或平行執行時：
    - 不會重複寫入同一筆 Log
    - 各實例生命週期互不影響
    - 可透過 `with LogClient(...) as log:` 或 `log.close()` 釋放檔案句柄
    """

    def __init__(
        self,
        pipeline: str,
        *,
        level: str | int = DEFAULT_LOG_LEVEL,
        log_dir: str | Path | None = None,
        enable_console: bool = True,
        enable_error_file: bool = True,
        format_mode: str = LOG_FORMAT_MODE,
        timezone_name: str = DEFAULT_TIMEZONE,
    ) -> None:
        self._pipeline: str = sanitize_pipeline_name(pipeline)
        self._logger_name: str = (
            f"pipeline.{self._pipeline}.{uuid.uuid4().hex[:8]}"
        )
        self._closed: bool = False

        self._logger, self._log_path, self._error_log_path = configure_logger(
            logger_name=self._logger_name,
            pipeline=self._pipeline,
            level=level,
            log_dir=log_dir,
            enable_console=enable_console,
            enable_error_file=enable_error_file,
            format_mode=format_mode,
            tz_name=timezone_name,
        )

    @property
    def pipeline(self) -> str:
        """回傳所屬 Pipeline 名稱。"""
        return self._pipeline

    @property
    def log_path(self) -> Path:
        """回傳當日 Pipeline 專屬日誌檔案路徑。"""
        return self._log_path

    @property
    def error_log_path(self) -> Path | None:
        """回傳當日集中錯誤日誌路徑（若未啟用則為 None）。"""
        return self._error_log_path

    @property
    def closed(self) -> bool:
        """回傳此 LogClient 是否已關閉釋放資源。"""
        return self._closed

    def __enter__(self) -> LogClient:
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()

    def _emit(
        self,
        level: int,
        message: str,
        *,
        stage: str | None = None,
        context: Mapping[str, Any] | None = None,
        exc_info: Any = None,
        kwargs: Mapping[str, Any] | None = None,
    ) -> None:
        if self._closed:
            return

        merged_context: dict[str, Any] = {}
        if context:
            merged_context.update(context)
        if kwargs:
            merged_context.update(kwargs)

        extra: dict[str, Any] = {
            "pipeline": self._pipeline,
            "stage": stage.strip() if isinstance(stage, str) and stage.strip() else None,
            "context": merged_context or None,
        }
        self._logger.log(level, message, exc_info=exc_info, extra=extra)

    def log(
        self,
        level: str | int,
        message: str,
        *,
        stage: str | None = None,
        context: Mapping[str, Any] | None = None,
        exc_info: Any = None,
        **kwargs: Any,
    ) -> None:
        """依指定等級寫入一筆結構化日誌。"""
        self._emit(
            normalize_log_level(level),
            message,
            stage=stage,
            context=context,
            exc_info=exc_info,
            kwargs=kwargs,
        )

    def debug(
        self,
        message: str,
        *,
        stage: str | None = None,
        context: Mapping[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        """寫入 DEBUG 等級日誌。"""
        self._emit(
            logging.DEBUG,
            message,
            stage=stage,
            context=context,
            kwargs=kwargs,
        )

    def info(
        self,
        message: str,
        *,
        stage: str | None = None,
        context: Mapping[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        """寫入 INFO 等級日誌。"""
        self._emit(
            logging.INFO,
            message,
            stage=stage,
            context=context,
            kwargs=kwargs,
        )

    def warning(
        self,
        message: str,
        *,
        stage: str | None = None,
        context: Mapping[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        """寫入 WARNING 等級日誌。"""
        self._emit(
            logging.WARNING,
            message,
            stage=stage,
            context=context,
            kwargs=kwargs,
        )

    def error(
        self,
        message: str,
        *,
        stage: str | None = None,
        context: Mapping[str, Any] | None = None,
        exc_info: Any = None,
        **kwargs: Any,
    ) -> None:
        """寫入 ERROR 等級日誌（同時寫入當日 errors.log）。"""
        self._emit(
            logging.ERROR,
            message,
            stage=stage,
            context=context,
            exc_info=exc_info,
            kwargs=kwargs,
        )

    def critical(
        self,
        message: str,
        *,
        stage: str | None = None,
        context: Mapping[str, Any] | None = None,
        exc_info: Any = None,
        **kwargs: Any,
    ) -> None:
        """寫入 CRITICAL 等級日誌（同時寫入當日 errors.log）。"""
        self._emit(
            logging.CRITICAL,
            message,
            stage=stage,
            context=context,
            exc_info=exc_info,
            kwargs=kwargs,
        )

    def exception(
        self,
        message: str,
        *,
        stage: str | None = None,
        context: Mapping[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        """於 except 區塊內寫入 ERROR 等級日誌並自動附上完整多行 Traceback。"""
        self._emit(
            logging.ERROR,
            message,
            stage=stage,
            context=context,
            exc_info=True,
            kwargs=kwargs,
        )

    def close(self) -> None:
        """關閉所有 FileHandler / StreamHandler 並從全域 Logger 登錄表移除，避免鎖檔與洩漏。"""
        if self._closed:
            return

        close_logger_handlers(self._logger)
        logging.Logger.manager.loggerDict.pop(self._logger_name, None)
        self._closed = True
