"""RSS 源抓取与解析模块。"""

from __future__ import annotations

import asyncio
import hashlib
import random
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, List, Optional

import aiohttp
import feedparser

from app.config.settings import settings
from app.utils.logger import logger
from app.utils.ssrf_guard import is_safe_url

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64; rv:121.0) Gecko/20100101 Firefox/121.0",
]

# 全局并发信号量
_fetch_semaphore: Optional[asyncio.Semaphore] = None


def _get_semaphore() -> asyncio.Semaphore:
    global _fetch_semaphore
    if _fetch_semaphore is None:
        _fetch_semaphore = asyncio.Semaphore(settings.max_concurrent_fetch)
    return _fetch_semaphore


@dataclass
class FeedEntry:
    """解析后的单条 RSS 条目。"""
    entry_id: str
    title: str
    link: str
    summary: str = ""
    published: Optional[datetime] = None
    raw: dict = field(default_factory=dict)


def _generate_entry_id(entry: dict) -> str:
    """根据 GUID > link > title+published 生成唯一 ID。"""
    guid = entry.get("id") or entry.get("guid")
    if guid:
        return guid
    link = entry.get("link", "")
    if link:
        return link
    title = entry.get("title", "")
    published = entry.get("published", "")
    raw = f"{title}|{published}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _parse_published(entry: dict) -> Optional[datetime]:
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if parsed:
        try:
            return datetime(*parsed[:6])
        except Exception:
            pass
    return None


async def fetch_feed(url: str) -> tuple[list[FeedEntry], Optional[str]]:
    """
    抓取并解析 RSS 源。

    Returns:
        (entries, error): 成功时 error 为 None，失败时 entries 为空列表。
    """
    if not is_safe_url(url):
        return [], "SSRF 防护：目标地址为非公网地址，拒绝访问"

    sem = _get_semaphore()
    async with sem:
        try:
            headers = {"User-Agent": random.choice(USER_AGENTS)}
            timeout = aiohttp.ClientTimeout(total=settings.request_timeout)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.get(url, headers=headers, ssl=False) as resp:
                    if resp.status != 200:
                        return [], f"HTTP 状态码 {resp.status}"
                    raw_content = await resp.read()
        except asyncio.TimeoutError:
            return [], "请求超时"
        except aiohttp.ClientError as e:
            return [], f"网络请求失败: {e}"
        except Exception as e:
            return [], f"未知网络错误: {e}"

    # 解析 feed
    try:
        feed = feedparser.parse(raw_content)
    except Exception as e:
        return [], f"RSS 解析异常: {e}"

    if feed.bozo and not feed.entries:
        bozo_exc = feed.get("bozo_exception", "未知解析错误")
        return [], f"RSS 解析失败: {bozo_exc}"

    entries: List[FeedEntry] = []
    for entry in feed.entries:
        try:
            entries.append(
                FeedEntry(
                    entry_id=_generate_entry_id(entry),
                    title=entry.get("title", "无标题"),
                    link=entry.get("link", ""),
                    summary=entry.get("summary", ""),
                    published=_parse_published(entry),
                    raw=entry,
                )
            )
        except Exception as e:
            logger.warning("解析单条 entry 失败: %s", e)
            continue

    return entries, None
