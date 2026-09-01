"""Asynchronous Redis client construction and cleanup."""

from redis.asyncio import Redis

from quantos.config import Settings


def create_redis_client(settings: Settings) -> Redis:
    """Construct a Redis client without opening a network connection."""
    return Redis(
        host=settings.redis_host,
        port=settings.redis_port,
        db=settings.redis_db,
        decode_responses=True,
    )


async def close_redis_client(client: Redis) -> None:
    """Close the Redis client and its connection pool."""
    await client.aclose()
