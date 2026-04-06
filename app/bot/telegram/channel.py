"""Telegram 推送渠道实现。"""

from __future__ import annotations

from telegram import Bot
from telegram.constants import ParseMode

from app.bot.base_channel import BasePushChannel
from app.utils.logger import logger


class TelegramChannel(BasePushChannel):
    def __init__(self, bot: Bot) -> None:
        self._bot = bot

    async def send_message(self, target_id: str, content: str, format_type: str = "markdown") -> bool:
        try:
            parse_mode = ParseMode.MARKDOWN if format_type == "markdown" else None
            await self._bot.send_message(
                chat_id=target_id,
                text=content,
                parse_mode=parse_mode,
                disable_web_page_preview=True,
            )
            return True
        except Exception as e:
            logger.error("Telegram 发送消息失败: target=%s, error=%s", target_id, e)
            # 降级：如果 Markdown 解析失败，尝试纯文本
            if format_type == "markdown":
                try:
                    await self._bot.send_message(
                        chat_id=target_id,
                        text=content,
                        disable_web_page_preview=True,
                    )
                    return True
                except Exception as e2:
                    logger.error("Telegram 纯文本降级也失败: target=%s, error=%s", target_id, e2)
            return False

    async def send_file(self, target_id: str, file_path: str, file_name: str) -> bool:
        try:
            with open(file_path, "rb") as f:
                await self._bot.send_document(
                    chat_id=target_id,
                    document=f,
                    filename=file_name,
                )
            return True
        except Exception as e:
            logger.error("Telegram 发送文件失败: target=%s, error=%s", target_id, e)
            return False

    async def start(self) -> None:
        pass

    async def stop(self) -> None:
        pass
