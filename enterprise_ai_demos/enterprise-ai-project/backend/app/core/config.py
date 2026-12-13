"""
强类型环境变量配置中心（兼容 pydantic-settings 与原生 Pydantic v2）
===================================================================
自动从当前工程目录向上递归加载 `.env`（同时读取当前项目的 MySQL 配置与工作区根目录的 AI_API_KEY）。
"""
from __future__ import annotations

import os
import urllib.parse
from pathlib import Path
from typing import List

from pydantic import BaseModel, Field


def _load_env_hierarchy() -> None:
    """从 backend 目录向上逐层读取 .env，靠近当前工程的配置优先级更高"""
    here = Path(__file__).resolve().parent
    for directory in [here, *here.parents]:
        env_file = directory / ".env"
        if env_file.is_file():
            for raw in env_file.read_text(encoding="utf-8").splitlines():
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k and k not in os.environ:
                    os.environ[k] = v


_load_env_hierarchy()


class Settings(BaseModel):
    app_name: str = "Enterprise AI Copilot Platform"
    app_version: str = "1.0.0"

    # LLM 网关配置
    ai_api_key: str = Field(default_factory=lambda: os.getenv("AI_API_KEY", ""))
    ai_base_url: str = Field(default_factory=lambda: os.getenv("AI_BASE_URL", "https://api.deepseek.com"))
    ai_model_name: str = Field(default_factory=lambda: os.getenv("AI_MODEL_NAME", "deepseek-chat"))
    ai_mock_mode: bool = Field(
        default_factory=lambda: os.getenv("AI_MOCK_MODE", "false").lower() in ("1", "true", "yes")
    )

    # MySQL 读写主库配置
    mysql_host: str = Field(default_factory=lambda: os.getenv("MYSQL_HOST", "127.0.0.1"))
    mysql_port: int = Field(default_factory=lambda: int(os.getenv("MYSQL_PORT", "3306")))
    mysql_user: str = Field(default_factory=lambda: os.getenv("MYSQL_USER", "root"))
    mysql_password: str = Field(default_factory=lambda: os.getenv("MYSQL_PASSWORD", "a123456"))
    mysql_database: str = Field(default_factory=lambda: os.getenv("MYSQL_DATABASE", "enterprise_ai_prod"))

    # Text-to-SQL 专用只读账号（若留空则复用上方账号并强制开启 READ ONLY 事务）
    mysql_readonly_user: str = Field(default_factory=lambda: os.getenv("MYSQL_READONLY_USER", ""))
    mysql_readonly_password: str = Field(default_factory=lambda: os.getenv("MYSQL_READONLY_PASSWORD", ""))

    # Redis 与限流配置
    redis_url: str = Field(default_factory=lambda: os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0"))
    rate_limit_per_minute: int = Field(default_factory=lambda: int(os.getenv("RATE_LIMIT_PER_MINUTE", "30")))

    # 安全与跨域配置
    jwt_secret_key: str = Field(
        default_factory=lambda: os.getenv("JWT_SECRET_KEY", "enterprise-ai-demo-secret-key-2026")
    )
    cors_origins_raw: str = Field(
        default_factory=lambda: os.getenv("CORS_ORIGINS", "http://localhost:8885,http://127.0.0.1:8885")
    )

    @property
    def cors_origins(self) -> List[str]:
        return [item.strip() for item in self.cors_origins_raw.split(",") if item.strip()]

    @property
    def sqlalchemy_server_url(self) -> str:
        """不带库名的连接串（用于首次启动自动 CREATE DATABASE IF NOT EXISTS）"""
        pwd = urllib.parse.quote_plus(self.mysql_password)
        return f"mysql+pymysql://{self.mysql_user}:{pwd}@{self.mysql_host}:{self.mysql_port}/?charset=utf8mb4"

    @property
    def sqlalchemy_rw_url(self) -> str:
        """业务读写连接池 URL"""
        pwd = urllib.parse.quote_plus(self.mysql_password)
        return (
            f"mysql+pymysql://{self.mysql_user}:{pwd}"
            f"@{self.mysql_host}:{self.mysql_port}/{self.mysql_database}?charset=utf8mb4"
        )

    @property
    def sqlalchemy_ro_url(self) -> str:
        """Text-to-SQL 只读连接池 URL"""
        ro_user = self.mysql_readonly_user or self.mysql_user
        ro_pwd = urllib.parse.quote_plus(
            self.mysql_readonly_password if self.mysql_readonly_user else self.mysql_password
        )
        return (
            f"mysql+pymysql://{ro_user}:{ro_pwd}"
            f"@{self.mysql_host}:{self.mysql_port}/{self.mysql_database}?charset=utf8mb4"
        )

    @property
    def mysql_dsn_safe(self) -> str:
        return f"mysql://{self.mysql_user}@{self.mysql_host}:{self.mysql_port}/{self.mysql_database}"


settings = Settings()
