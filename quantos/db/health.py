"""PostgreSQL health checks that do not expose connection details."""

import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

logger = structlog.get_logger(__name__)


async def check_database_health(engine: AsyncEngine) -> bool:
    """Return whether PostgreSQL accepts a minimal query."""
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    except Exception as error:
        logger.warning(
            "postgres_health_check_failed",
            error_type=type(error).__name__,
        )
        return False
    return True
