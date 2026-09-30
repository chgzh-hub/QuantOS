"""Application service enforcing the sole Order lifecycle mutation boundary."""

from sqlalchemy.ext.asyncio import AsyncSession

from quantos.execution.models import ExecutionAttempt, ExecutionPolicy, ExecutionRequest
from quantos.execution.order_lifecycle import (
    ExecutableOrderInstruction,
    OrderFactoryPolicy,
    OrderLifecycleBundle,
    OrderLifecycleCommand,
)
from quantos.persistence.repositories.order_lifecycle import (
    SQLAlchemyOrderLifecycleRepository,
)


class OrderLifecycleService:
    def __init__(self, repository: SQLAlchemyOrderLifecycleRepository) -> None:
        self._repository = repository

    async def create_order(
        self,
        *,
        request: ExecutionRequest,
        attempt: ExecutionAttempt,
        instruction: ExecutableOrderInstruction,
        execution_policy: ExecutionPolicy,
        factory_policy: OrderFactoryPolicy,
    ) -> OrderLifecycleBundle:
        return await self._repository.create_order(
            request=request,
            attempt=attempt,
            instruction=instruction,
            execution_policy=execution_policy,
            factory_policy=factory_policy,
        )

    async def transition(self, command: OrderLifecycleCommand) -> OrderLifecycleBundle:
        return await self._repository.transition(command)

    async def transition_in_session(
        self, session: AsyncSession, command: OrderLifecycleCommand
    ) -> OrderLifecycleBundle:
        """Preserve the lifecycle service boundary in a shared atomic UoW."""
        return await self._repository.transition_in_session(session, command)
