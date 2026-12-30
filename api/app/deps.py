import redis.asyncio as aioredis
from fastapi import Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .db import get_db
from .models import User
from .security import read_token

_redis = aioredis.from_url(settings.redis_url, decode_responses=True)


async def session_user(db: AsyncSession, token: str | None) -> User | None:
    d = read_token(token) if token else None
    user = await db.get(User, d[0]) if d else None
    return user if user and (user.session_version or 0) == d[1] else None


async def current_user(request: Request, db: AsyncSession = Depends(get_db)) -> User:
    token = request.cookies.get("session")
    auth = request.headers.get("authorization", "")
    if not token and auth.lower().startswith("bearer "):
        token = auth[7:]
    user = await session_user(db, token)
    if not user:
        raise HTTPException(401, "Not signed in")
    return user


async def rate_limit(user: User = Depends(current_user)) -> User:
    """Fixed window per user per minute. Fails open if Redis is down (availability over strictness)."""
    try:
        key = f"rl:{user.id}"
        n = await _redis.incr(key)
        if n == 1:
            await _redis.expire(key, 60)
        if n > settings.rate_limit_per_minute:
            raise HTTPException(429, "Too many requests, slow down")
    except HTTPException:
        raise
    except Exception:
        pass
    return user


async def ip_rate_limit(request: Request) -> None:
    """Brute-force guard for sign-in/sign-up: 20 attempts per minute per IP. Behind a proxy run uvicorn with --proxy-headers."""
    ip = request.client.host if request.client else "unknown"
    try:
        key = f"rlip:{request.url.path}:{ip}"
        n = await _redis.incr(key)
        if n == 1:
            await _redis.expire(key, 60)
        if n > 20:
            raise HTTPException(429, "Too many attempts. Wait a minute and try again.")
    except HTTPException:
        raise
    except Exception:
        pass
