"""用户服务层。"""

from __future__ import annotations

from app.config.settings import settings
from app.models.database import get_session
from app.models.entities import User


async def get_or_create_user(user_id: int) -> User:
    """获取用户，不存在则自动创建。"""
    async with get_session() as session:
        user = await session.get(User, user_id)
        if not user:
            user = User(
                user_id=user_id,
                is_admin=user_id in settings.admin_ids,
                default_interval=settings.default_interval,
            )
            session.add(user)
        return user


async def is_admin(user_id: int) -> bool:
    return user_id in settings.admin_ids


async def get_user(user_id: int) -> User | None:
    async with get_session() as session:
        return await session.get(User, user_id)
