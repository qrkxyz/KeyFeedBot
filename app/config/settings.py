"""应用配置管理，基于 pydantic-settings 实现环境变量加载。"""

from __future__ import annotations

import os
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=os.getenv("ENV_FILE", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Telegram Bot
    telegram_bot_token: str = ""
    admin_ids: List[int] = []

    # 全局调度
    default_interval: int = 300
    user_min_interval: int = 60
    admin_min_interval: int = 1
    max_subscription_per_user: int = 50
    max_concurrent_fetch: int = 10

    # 日志
    log_level: str = "INFO"
    log_retention_days: int = 7

    # 数据库
    database_url: str = "sqlite+aiosqlite:///data/rss_bot.db"

    # 通知频率控制（秒）
    error_notify_cooldown: int = 3600

    # 失败熔断阈值
    parse_fail_disable_threshold: int = 10
    network_fail_notify_threshold: int = 5
    network_fail_disable_threshold: int = 15
    push_fail_disable_threshold: int = 3

    # HTTP 请求
    request_timeout: int = 30


settings = Settings()
