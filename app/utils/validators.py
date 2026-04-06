"""输入校验工具。"""

from __future__ import annotations

import re
from urllib.parse import urlparse


def is_valid_rss_url(url: str) -> bool:
    """校验 URL 格式是否合法（HTTP/HTTPS）。"""
    try:
        parsed = urlparse(url)
        return parsed.scheme in ("http", "https") and bool(parsed.netloc)
    except Exception:
        return False


def validate_interval(seconds: int, is_admin: bool, min_user: int = 60, min_admin: int = 1) -> tuple[bool, str]:
    """校验刷新间隔是否在合法范围内。返回 (是否合法, 错误信息)。"""
    min_val = min_admin if is_admin else min_user
    if seconds < min_val:
        role = "管理员" if is_admin else "普通用户"
        return False, f"{role}最小刷新间隔为 {min_val} 秒，当前设置 {seconds} 秒不合法"
    if not is_admin and seconds > 86400:
        return False, f"普通用户最大刷新间隔为 86400 秒（1天），当前设置 {seconds} 秒不合法"
    return True, ""


def sanitize_keywords(raw: str) -> list[str]:
    """解析用空格分隔的关键词字符串，自动过滤空值。"""
    return [kw.strip() for kw in re.split(r"\s+", raw.strip()) if kw.strip()]
