"""Shared connections to Redis and outgoing HTTP services."""

from functools import lru_cache

import httpx
import redis

from .config import loadSettings


@lru_cache(maxsize=1)
def openRedis() -> redis.Redis:
    """Open the shared Redis connection pool.

    Returns:
        A Redis client that returns text instead of bytes.
    """
    settings = loadSettings()
    if settings.redis_url:
        return redis.Redis.from_url(
            settings.redis_url.get_secret_value(), decode_responses=True, socket_connect_timeout=5, socket_timeout=5
        )
    return redis.Redis(
        host=settings.redis_host,
        port=settings.redis_port,
        password=settings.redis_password.get_secret_value() or None,
        decode_responses=True,
        socket_connect_timeout=5,
        socket_timeout=5,
    )


@lru_cache(maxsize=1)
def openHttpClient() -> httpx.Client:
    """Open the shared HTTP client used to call Okta.

    Returns:
        An HTTP client with a short timeout that does not follow redirects.
    """
    return httpx.Client(timeout=10, follow_redirects=False)
