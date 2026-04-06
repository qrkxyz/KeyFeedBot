"""健康检查工具，供 Docker HEALTHCHECK 使用。"""

from __future__ import annotations


def health_check() -> bool:
    """基础健康检查：验证数据库文件可达。"""
    import os
    db_path = os.path.join(os.getcwd(), "data", "rss_bot.db")
    return os.path.exists(db_path)


if __name__ == "__main__":
    import sys
    sys.exit(0 if health_check() else 1)
