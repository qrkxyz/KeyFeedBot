"""任务调度器：管理每条订阅的定时抓取任务。"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.config.settings import settings
from app.core.keyword_matcher import format_push_message, match_entry
from app.core.rss_fetcher import fetch_feed
from app.models.database import get_session
from app.models.entities import FeedLog, Subscription
from app.utils.logger import logger

if TYPE_CHECKING:
    from app.bot.base_channel import BasePushChannel

_scheduler: Optional[AsyncIOScheduler] = None
_channel: Optional["BasePushChannel"] = None

# 错误通知冷却追踪：subscription_id -> 上次通知时间
_error_notify_cooldown: dict[int, datetime] = {}


def get_scheduler() -> AsyncIOScheduler:
    global _scheduler
    if _scheduler is None:
        _scheduler = AsyncIOScheduler(timezone="Asia/Shanghai")
    return _scheduler


def set_channel(channel: "BasePushChannel") -> None:
    global _channel
    _channel = channel


def _job_id(subscription_id: int) -> str:
    return f"rss_fetch_{subscription_id}"


async def add_job(sub: Subscription) -> None:
    """为订阅添加/更新调度任务。"""
    scheduler = get_scheduler()
    job_id = _job_id(sub.id)

    # 先移除旧任务
    existing = scheduler.get_job(job_id)
    if existing:
        scheduler.remove_job(job_id)

    scheduler.add_job(
        _fetch_and_push,
        "interval",
        seconds=sub.interval,
        id=job_id,
        args=[sub.id],
        next_run_time=datetime.now() + timedelta(seconds=5),  # 首次5秒后执行
        misfire_grace_time=60,
        max_instances=1,
    )
    logger.info("调度任务已添加/更新: sub_id=%s, interval=%ss", sub.id, sub.interval)


async def remove_job(subscription_id: int) -> None:
    """移除订阅的调度任务。"""
    scheduler = get_scheduler()
    job_id = _job_id(subscription_id)
    existing = scheduler.get_job(job_id)
    if existing:
        scheduler.remove_job(job_id)
        logger.info("调度任务已移除: sub_id=%s", subscription_id)


async def _fetch_and_push(subscription_id: int) -> None:
    """核心抓取-匹配-推送流程。"""
    from sqlalchemy import select

    async with get_session() as session:
        sub = await session.get(Subscription, subscription_id)
        if not sub or not sub.status:
            await remove_job(subscription_id)
            return

        # 抓取
        entries, error = await fetch_feed(sub.rss_url)

        if error:
            sub.failure_count += 1
            sub.last_error = error
            logger.warning("抓取失败: sub_id=%s, url=%s, error=%s, count=%s",
                           sub.id, sub.rss_url, error, sub.failure_count)

            # 判断是否需要禁用
            threshold = settings.parse_fail_disable_threshold
            if sub.failure_count >= threshold:
                sub.status = False
                await remove_job(subscription_id)
                logger.error("订阅已自动禁用: sub_id=%s, url=%s", sub.id, sub.rss_url)

            # 发送异常通知（冷却控制）
            await _notify_error(sub)

            session.add(sub)
            return

        # 抓取成功，重置失败计数
        sub.failure_count = 0
        sub.last_error = None
        sub.last_fetch_time = datetime.now()

        # 获取关键词列表
        keywords = [kw.keyword for kw in sub.keywords]

        # 筛选新内容（按 entry_id 去重）
        from sqlalchemy import select as sa_select
        existing_ids_result = await session.execute(
            sa_select(FeedLog.entry_id).where(FeedLog.subscription_id == sub.id)
        )
        existing_ids = set(existing_ids_result.scalars().all())

        new_entries = [e for e in entries if e.entry_id not in existing_ids]

        # 首次抓取：记录所有 entry 但不推送，避免历史内容轰炸
        if sub.last_entry_id is None and new_entries:
            for entry in new_entries:
                session.add(FeedLog(
                    subscription_id=sub.id,
                    entry_id=entry.entry_id,
                    push_status=True,
                ))
            sub.last_entry_id = new_entries[0].entry_id
            session.add(sub)
            logger.info("首次抓取，记录 %d 条历史内容: sub_id=%s", len(new_entries), sub.id)
            return

        pushed_count = 0
        for entry in new_entries:
            matched, matched_kws = match_entry(entry, keywords)
            if not matched:
                # 记录为已处理但不推送
                session.add(FeedLog(
                    subscription_id=sub.id,
                    entry_id=entry.entry_id,
                    push_status=True,
                ))
                continue

            # 推送
            msg = format_push_message(entry, matched_kws)
            push_ok = False
            if _channel:
                try:
                    push_ok = await _channel.send_message(sub.target_chat_id, msg, format_type="markdown")
                except Exception as e:
                    logger.error("推送异常: sub_id=%s, error=%s", sub.id, e)
                    push_ok = False

            if not push_ok:
                sub.failure_count += 1
                sub.last_error = "推送失败"
                if sub.failure_count >= settings.push_fail_disable_threshold:
                    sub.status = False
                    await remove_job(subscription_id)
                    logger.error("推送连续失败，订阅已禁用: sub_id=%s", sub.id)
                await _notify_error(sub)

            session.add(FeedLog(
                subscription_id=sub.id,
                entry_id=entry.entry_id,
                push_status=push_ok,
            ))
            if push_ok:
                pushed_count += 1

        if new_entries:
            sub.last_entry_id = new_entries[0].entry_id

        session.add(sub)

        if pushed_count:
            logger.info("推送完成: sub_id=%s, pushed=%d/%d", sub.id, pushed_count, len(new_entries))


async def _notify_error(sub: Subscription) -> None:
    """发送异常通知给订阅归属用户（带冷却控制）。"""
    if not _channel:
        return

    now = datetime.now()
    last_notify = _error_notify_cooldown.get(sub.id)
    if last_notify and (now - last_notify).total_seconds() < settings.error_notify_cooldown:
        return

    _error_notify_cooldown[sub.id] = now

    action = "将自动重试"
    if not sub.status:
        action = "该订阅已自动禁用，请检查 RSS 地址后重新启用"
    elif sub.failure_count >= settings.parse_fail_disable_threshold - 2:
        action = f"将继续重试，连续失败 {settings.parse_fail_disable_threshold} 次将自动禁用"

    msg = (
        f"⚠️ 订阅异常通知\n"
        f"RSS地址：{sub.rss_url}\n"
        f"错误原因：{sub.last_error}\n"
        f"累计失败：{sub.failure_count}次\n"
        f"处理动作：{action}"
    )

    try:
        await _channel.send_message(str(sub.user_id), msg, format_type="text")
    except Exception as e:
        logger.error("发送异常通知失败: user_id=%s, error=%s", sub.user_id, e)


async def restore_all_jobs() -> None:
    """服务启动时，从数据库恢复所有启用的订阅调度任务。"""
    from sqlalchemy import select

    async with get_session() as session:
        result = await session.execute(
            select(Subscription).where(Subscription.status == True)  # noqa: E712
        )
        subs = result.scalars().all()

    for sub in subs:
        await add_job(sub)

    logger.info("已恢复 %d 个调度任务", len(subs))
