"""RSS 关键词订阅推送机器人 - 程序入口。"""

from __future__ import annotations

import asyncio
import os
import sys

# 确保项目根目录在 sys.path 中
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv

# 加载 .env 文件
for env_path in [".env", "deploy/.env"]:
    if os.path.exists(env_path):
        load_dotenv(env_path)
        break

from telegram.ext import ApplicationBuilder

from app.bot.telegram.channel import TelegramChannel
from app.bot.telegram.handlers import get_handlers
from app.config.settings import settings
from app.core.scheduler import get_scheduler, restore_all_jobs, set_channel
from app.models.database import init_db
from app.utils.logger import logger


async def post_init(application) -> None:
    """应用启动后的初始化：建表、恢复调度、启动调度器。"""
    logger.info("正在初始化数据库...")
    await init_db()

    # 设置推送渠道
    channel = TelegramChannel(application.bot)
    set_channel(channel)

    # 恢复调度任务
    logger.info("正在恢复调度任务...")
    await restore_all_jobs()

    # 启动调度器
    scheduler = get_scheduler()
    if not scheduler.running:
        scheduler.start()
        logger.info("APScheduler 调度器已启动")

    logger.info("RSS Bot 启动完成！")


async def post_shutdown(application) -> None:
    """应用关闭时的清理。"""
    scheduler = get_scheduler()
    if scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("APScheduler 调度器已关闭")
    logger.info("RSS Bot 已停止")


def main() -> None:
    if not settings.telegram_bot_token:
        logger.error("TELEGRAM_BOT_TOKEN 未配置，请设置环境变量后重启")
        sys.exit(1)

    logger.info("正在启动 RSS 关键词订阅推送机器人...")

    # 确保数据目录存在
    os.makedirs("data", exist_ok=True)
    os.makedirs("logs", exist_ok=True)

    application = (
        ApplicationBuilder()
        .token(settings.telegram_bot_token)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )

    # 注册所有 handler
    for handler in get_handlers():
        application.add_handler(handler)

    # 启动轮询
    application.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
