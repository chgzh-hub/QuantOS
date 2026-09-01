"""Redis health checks that expose no connection details."""

import structlog
from redis.asyncio import Redis

logger = structlog.get_logger(__name__)


async def check_redis_health(client: Redis) -> bool:
    """Return whether Redis responds successfully to PING."""
    try:
        return bool(await client.ping())
    except Exception as error:
        logger.warning(
            "redis_health_check_failed",
            error_type=type(error).__name__,
        )
        return False
