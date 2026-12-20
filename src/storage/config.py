from dataclasses import dataclass, field
import os
from pathlib import Path
from typing import Optional, Union

from dotenv import load_dotenv


@dataclass(frozen=True)
class PostgreConfig:
    """PostgreSQL 連線與連線池設定。"""

    host: str
    port: int
    user: str
    password: str = field(repr=False)
    database: str
    # connection pool
    min_size: int = 1
    max_size: int = 10
    timeout: float = 30.0
    max_idle: float = 300.0

    def __post_init__(self) -> None:
        if not (1 <= self.port <= 65535):
            raise ValueError(f"port must be between 1 and 65535, got {self.port}")
        if self.min_size < 0:
            raise ValueError(f"min_size must be >= 0, got {self.min_size}")
        if self.max_size < 1:
            raise ValueError(f"max_size must be >= 1, got {self.max_size}")
        if self.min_size > self.max_size:
            raise ValueError(
                f"min_size ({self.min_size}) cannot be greater than max_size ({self.max_size})"
            )
        if self.timeout <= 0:
            raise ValueError(f"timeout must be > 0, got {self.timeout}")
        if self.max_idle <= 0:
            raise ValueError(f"max_idle must be > 0, got {self.max_idle}")

    @classmethod
    def from_env(
        cls,
        env_file: Optional[Union[str, Path]] = None,
        prefix: str = "POSTGRES_",
        load_env: bool = True,
    ) -> "PostgreConfig":
        """從環境變數（或指定 .env 檔案）建立 PostgreConfig。

        預設讀取變數：
        - `{prefix}HOST` (預設: localhost)
        - `{prefix}PORT` (預設: 5432)
        - `{prefix}USER` (必填)
        - `{prefix}PASSWORD` (必填)
        - `{prefix}DB` (必填)
        - `{prefix}POOL_MIN_SIZE` (預設: 1)
        - `{prefix}POOL_MAX_SIZE` (預設: 10)
        - `{prefix}POOL_TIMEOUT` (預設: 30.0)
        - `{prefix}POOL_MAX_IDLE` (預設: 300.0)
        """
        if load_env:
            load_dotenv(dotenv_path=env_file)

        def _require(name: str) -> str:
            key = f"{prefix}{name}"
            value = os.getenv(key)
            if value is None or value == "":
                raise ValueError(f"Missing required environment variable: {key}")
            return value

        def _optional(name: str, default: str) -> str:
            value = os.getenv(f"{prefix}{name}")
            return value if value not in (None, "") else default

        return cls(
            host=_optional("HOST", "localhost"),
            port=int(_optional("PORT", "5432")),
            user=_require("USER"),
            password=_require("PASSWORD"),
            database=_require("DB"),
            min_size=int(_optional("POOL_MIN_SIZE", "1")),
            max_size=int(_optional("POOL_MAX_SIZE", "10")),
            timeout=float(_optional("POOL_TIMEOUT", "30.0")),
            max_idle=float(_optional("POOL_MAX_IDLE", "300.0")),
        )
