"""关键词匹配引擎。"""

from __future__ import annotations

from app.core.rss_fetcher import FeedEntry


def match_entry(entry: FeedEntry, keywords: list[str]) -> tuple[bool, list[str]]:
    """
    对单条 entry 执行关键词匹配。

    Args:
        entry: RSS 条目
        keywords: 关键词列表，为空时表示全量订阅

    Returns:
        (是否匹配, 匹配到的关键词列表)
    """
    if not keywords:
        return True, []

    text = f"{entry.title} {entry.summary}".lower()
    matched = [kw for kw in keywords if kw.lower() in text]
    return bool(matched), matched


def format_push_message(entry: FeedEntry, matched_keywords: list[str], feed_title: str = "") -> str:
    """格式化推送消息内容（Markdown）。"""
    parts = [f"📰 *{_escape_md(entry.title)}*"]

    if entry.published:
        parts.append(f"⏰ 发布时间：{entry.published.strftime('%Y-%m-%d %H:%M')}")

    if feed_title:
        parts.append(f"🔗 来源：{_escape_md(feed_title)}")

    if matched_keywords:
        kw_text = ", ".join(f"`{kw}`" for kw in matched_keywords)
        parts.append(f"🔑 匹配关键词：{kw_text}")

    if entry.summary:
        summary = entry.summary[:300]
        if len(entry.summary) > 300:
            summary += "..."
        # 去除 HTML 标签
        import re
        summary = re.sub(r"<[^>]+>", "", summary).strip()
        if summary:
            parts.append(f"\n{_escape_md(summary)}")

    if entry.link:
        parts.append(f"\n🔗 [阅读原文]({entry.link})")

    return "\n".join(parts)


def _escape_md(text: str) -> str:
    """转义 Telegram MarkdownV2 特殊字符。"""
    # 对于普通 Markdown 模式，只需转义少量字符
    return text.replace("*", "\\*").replace("_", "\\_").replace("`", "\\`").replace("[", "\\[")
