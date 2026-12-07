"""演示用会话与当前用户依赖（内存态 token -> User；虚构平台不做生产级鉴权）。"""

from __future__ import annotations

from fastapi import Header, HTTPException

from .models import User

# 演示用会话：用户名 -> User（重启失效）。
SESSIONS: dict[str, User] = {}


def current_user(username: str | None = None) -> User:
    if not username:
        raise HTTPException(401, "未登录")
    user = SESSIONS.get(username)
    if not user:
        raise HTTPException(401, "会话已失效，请重新登录")
    return user


def get_current_user(x_username: str | None = Header(default=None)) -> User:
    return current_user(x_username)


def has_role(user: User, role: str) -> bool:
    return role in (user.role or "").split(",")
