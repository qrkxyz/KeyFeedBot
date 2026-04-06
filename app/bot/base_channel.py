"""推送渠道抽象基类。"""

from __future__ import annotations

from abc import ABC, abstractmethod


class BasePushChannel(ABC):
    @abstractmethod
    async def send_message(self, target_id: str, content: str, format_type: str = "markdown") -> bool:
        """推送文本消息。"""
        pass

    @abstractmethod
    async def send_file(self, target_id: str, file_path: str, file_name: str) -> bool:
        """推送文件（OPML/TXT 配置文件）。"""
        pass

    @abstractmethod
    async def start(self) -> None:
        """启动渠道服务。"""
        pass

    @abstractmethod
    async def stop(self) -> None:
        """停止渠道服务。"""
        pass
