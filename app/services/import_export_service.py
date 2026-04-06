"""OPML / TXT 导入导出服务。"""

from __future__ import annotations

import os
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Optional
from xml.dom import minidom

from sqlalchemy import select

from app.models.database import get_session
from app.models.entities import Keyword, Subscription
from app.utils.logger import logger
from app.utils.validators import is_valid_rss_url


# ────────────── OPML ──────────────


async def export_opml(user_id: int) -> Optional[str]:
    """导出用户订阅为 OPML 文件，返回文件路径。"""
    async with get_session() as session:
        result = await session.execute(
            select(Subscription).where(Subscription.user_id == user_id)
        )
        subs = result.scalars().all()

    if not subs:
        return None

    opml = ET.Element("opml", version="2.0")
    head = ET.SubElement(opml, "head")
    ET.SubElement(head, "title").text = "RSS Subscriptions"
    ET.SubElement(head, "dateCreated").text = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    body = ET.SubElement(opml, "body")

    for sub in subs:
        ET.SubElement(body, "outline", type="rss", text=sub.rss_url, xmlUrl=sub.rss_url)

    xml_str = minidom.parseString(ET.tostring(opml, encoding="unicode")).toprettyxml(indent="  ")

    date_str = datetime.now().strftime("%Y%m%d")
    filename = f"rss_subscription_{user_id}_{date_str}.opml"
    filepath = os.path.join("data", filename)
    os.makedirs("data", exist_ok=True)

    with open(filepath, "w", encoding="utf-8") as f:
        f.write(xml_str)

    return filepath


async def import_opml(user_id: int, content: str) -> tuple[int, int, list[str]]:
    """
    解析 OPML 内容并返回 (成功数, 失败数, 错误列表)。
    注意：仅返回解析结果，实际添加由调用方执行。
    """
    success = 0
    fail = 0
    errors: list[str] = []
    urls: list[str] = []

    try:
        root = ET.fromstring(content)
    except ET.ParseError as e:
        return 0, 1, [f"OPML 格式解析失败: {e}"]

    for outline in root.iter("outline"):
        xml_url = outline.get("xmlUrl") or outline.get("xmlurl") or outline.get("url")
        if not xml_url:
            continue
        if is_valid_rss_url(xml_url):
            urls.append(xml_url)
            success += 1
        else:
            fail += 1
            errors.append(f"无效地址: {xml_url}")

    return success, fail, errors, urls  # type: ignore[return-value]


# ────────────── TXT (关键词配置) ──────────────


async def export_keywords_txt(user_id: int) -> Optional[str]:
    """导出用户关键词配置为 TXT 文件。"""
    async with get_session() as session:
        result = await session.execute(
            select(Subscription).where(Subscription.user_id == user_id)
        )
        subs = result.scalars().all()

    if not subs:
        return None

    lines: list[str] = []
    for sub in subs:
        lines.append(sub.rss_url)
        for kw in sub.keywords:
            lines.append(f"  {kw.keyword}")

    date_str = datetime.now().strftime("%Y%m%d")
    filename = f"rss_keywords_{user_id}_{date_str}.txt"
    filepath = os.path.join("data", filename)
    os.makedirs("data", exist_ok=True)

    with open(filepath, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    return filepath


def parse_keywords_txt(content: str) -> tuple[list[tuple[str, list[str]]], list[str]]:
    """
    解析关键词 TXT 格式。

    Returns:
        ([(rss_url, [keywords]), ...], errors)
    """
    results: list[tuple[str, list[str]]] = []
    errors: list[str] = []
    current_url: Optional[str] = None
    current_keywords: list[str] = []

    for line_no, raw_line in enumerate(content.splitlines(), start=1):
        line = raw_line.rstrip()
        if not line:
            continue

        # 缩进行 → 关键词
        if line.startswith((" ", "\t")):
            kw = line.strip()
            if not current_url:
                errors.append(f"第 {line_no} 行: 关键词 '{kw}' 没有对应的 RSS 地址")
                continue
            if kw:
                current_keywords.append(kw)
        else:
            # 保存上一组
            if current_url:
                results.append((current_url, current_keywords))

            url = line.strip()
            if is_valid_rss_url(url):
                current_url = url
                current_keywords = []
            else:
                errors.append(f"第 {line_no} 行: 无效的 RSS 地址 '{url}'")
                current_url = None
                current_keywords = []

    # 保存最后一组
    if current_url:
        results.append((current_url, current_keywords))

    return results, errors
