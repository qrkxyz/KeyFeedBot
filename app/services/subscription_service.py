"""订阅管理服务层。"""

from __future__ import annotations

from typing import Optional

from sqlalchemy import select

from app.config.settings import settings
from app.core.scheduler import add_job, remove_job
from app.models.database import get_session
from app.models.entities import FeedLog, Keyword, Subscription, User
from app.utils.logger import logger


async def add_subscription(
    user_id: int,
    rss_url: str,
    keywords: list[str],
    target_chat_id: str,
    target_username: Optional[str] = None,
    interval: Optional[int] = None,
) -> tuple[Optional[Subscription], str]:
    """
    添加订阅。

    Returns:
        (subscription, error_msg): 成功时 error_msg 为空字符串。
    """
    async with get_session() as session:
        user = await session.get(User, user_id)
        if not user:
            return None, "用户不存在，请先发送 /start"

        # 检查订阅数限制
        is_admin_user = user_id in settings.admin_ids
        if not is_admin_user:
            result = await session.execute(
                select(Subscription).where(Subscription.user_id == user_id)
            )
            count = len(result.scalars().all())
            if count >= settings.max_subscription_per_user:
                return None, f"已达订阅上限 {settings.max_subscription_per_user} 条"

        # 检查重复
        result = await session.execute(
            select(Subscription).where(
                Subscription.user_id == user_id,
                Subscription.rss_url == rss_url,
                Subscription.target_chat_id == target_chat_id,
            )
        )
        existing = result.scalar_one_or_none()
        if existing:
            return None, "该 RSS 源已订阅到相同目标"

        # 确定间隔
        sub_interval = interval or user.default_interval

        sub = Subscription(
            user_id=user_id,
            rss_url=rss_url,
            interval=sub_interval,
            target_chat_id=target_chat_id,
            target_username=target_username,
            status=True,
        )
        session.add(sub)
        await session.flush()  # 获取 sub.id

        # 添加关键词
        for kw in keywords:
            session.add(Keyword(subscription_id=sub.id, keyword=kw))

        await session.flush()

        # 启动调度任务
        await add_job(sub)

        logger.info("新增订阅: user=%s, url=%s, target=%s, keywords=%s",
                     user_id, rss_url, target_chat_id, keywords)
        return sub, ""


async def list_subscriptions(user_id: int) -> list[Subscription]:
    """获取用户所有订阅。"""
    async with get_session() as session:
        result = await session.execute(
            select(Subscription).where(Subscription.user_id == user_id)
        )
        return list(result.scalars().all())


async def delete_subscription(user_id: int, subscription_id: int) -> tuple[bool, str]:
    """删除订阅。"""
    async with get_session() as session:
        sub = await session.get(Subscription, subscription_id)
        if not sub:
            return False, "订阅不存在"
        if sub.user_id != user_id:
            return False, "无权删除此订阅"

        await remove_job(sub.id)
        await session.delete(sub)
        logger.info("删除订阅: user=%s, sub_id=%s", user_id, subscription_id)
        return True, ""


async def toggle_subscription(user_id: int, subscription_id: int) -> tuple[bool, str, bool]:
    """切换订阅启用/禁用。返回 (成功, 错误信息, 新状态)。"""
    async with get_session() as session:
        sub = await session.get(Subscription, subscription_id)
        if not sub:
            return False, "订阅不存在", False
        if sub.user_id != user_id:
            return False, "无权操作此订阅", False

        sub.status = not sub.status
        if sub.status:
            sub.failure_count = 0
            sub.last_error = None
            await add_job(sub)
        else:
            await remove_job(sub.id)

        session.add(sub)
        return True, "", sub.status


async def update_interval(user_id: int, subscription_id: int, interval: int) -> tuple[bool, str]:
    """更新订阅刷新间隔。"""
    async with get_session() as session:
        sub = await session.get(Subscription, subscription_id)
        if not sub:
            return False, "订阅不存在"
        if sub.user_id != user_id:
            return False, "无权操作此订阅"

        sub.interval = interval
        session.add(sub)
        if sub.status:
            await add_job(sub)

        return True, ""


async def update_default_interval(user_id: int, interval: int) -> bool:
    """更新用户全局默认间隔。"""
    async with get_session() as session:
        user = await session.get(User, user_id)
        if not user:
            return False
        user.default_interval = interval
        session.add(user)
        return True


async def add_keyword(user_id: int, subscription_id: int, keyword: str) -> tuple[bool, str]:
    async with get_session() as session:
        sub = await session.get(Subscription, subscription_id)
        if not sub or sub.user_id != user_id:
            return False, "订阅不存在或无权操作"

        # 检查重复
        result = await session.execute(
            select(Keyword).where(
                Keyword.subscription_id == subscription_id,
                Keyword.keyword == keyword,
            )
        )
        if result.scalar_one_or_none():
            return False, f"关键词 '{keyword}' 已存在"

        session.add(Keyword(subscription_id=subscription_id, keyword=keyword))
        return True, ""


async def remove_keyword(user_id: int, subscription_id: int, keyword_id: int) -> tuple[bool, str]:
    async with get_session() as session:
        sub = await session.get(Subscription, subscription_id)
        if not sub or sub.user_id != user_id:
            return False, "订阅不存在或无权操作"

        kw = await session.get(Keyword, keyword_id)
        if not kw or kw.subscription_id != subscription_id:
            return False, "关键词不存在"

        await session.delete(kw)
        return True, ""


async def clear_keywords(user_id: int, subscription_id: int) -> tuple[bool, str]:
    async with get_session() as session:
        sub = await session.get(Subscription, subscription_id)
        if not sub or sub.user_id != user_id:
            return False, "订阅不存在或无权操作"

        result = await session.execute(
            select(Keyword).where(Keyword.subscription_id == subscription_id)
        )
        for kw in result.scalars().all():
            await session.delete(kw)
        return True, ""


async def delete_all_subscriptions(user_id: int) -> int:
    """删除用户所有订阅。返回删除数量。"""
    async with get_session() as session:
        result = await session.execute(
            select(Subscription).where(Subscription.user_id == user_id)
        )
        subs = result.scalars().all()
        count = len(subs)
        for sub in subs:
            await remove_job(sub.id)
            await session.delete(sub)
        return count
