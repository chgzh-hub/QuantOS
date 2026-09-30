"""Transactional durable accounting history and deterministic recovery."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import cast
from uuid import UUID

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from quantos.core.models import Trade
from quantos.db.session import session_scope
from quantos.persistence.exceptions import RepositoryError
from quantos.persistence.models import (
    PortfolioAccountingStateORM,
    PortfolioAccountingTransitionORM,
)
from quantos.portfolio.accounting_engine import PortfolioAccountingEngine
from quantos.portfolio.accounting_models import (
    PortfolioAccountingState,
    PortfolioTradeApplication,
    PortfolioTradeTransition,
    TradeAccountingContext,
    TradeAccountingPolicy,
    trade_semantic_hash,
)
from quantos.recovery.models import (
    DurableAccountingHistory,
    DurableAccountingTransitionFact,
    PortfolioRecoverySnapshot,
)


class SQLAlchemyPortfolioAccountingStateRepository:
    """Persist exact accounting states and replayable transition inputs."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[AsyncSession]:
        try:
            async with session_scope(self._session_factory) as session:
                yield session
        except RepositoryError:
            raise
        except IntegrityError:
            raise RepositoryError(
                "Portfolio recovery transaction violated ledger integrity."
            ) from None
        except (SQLAlchemyError, ValidationError, ValueError):
            raise RepositoryError(
                "Portfolio recovery operation failed safely."
            ) from None

    async def persist_initial(
        self, state: PortfolioAccountingState
    ) -> PortfolioAccountingState:
        if state.sequence != 0 or state.applied_trades:
            raise RepositoryError("Initial accounting state must have sequence zero.")
        async with self._session() as session:
            await self._lock_portfolio(session, state.portfolio_id)
            existing = await session.get(PortfolioAccountingStateORM, state.state_id)
            if existing is not None:
                recovered = self._state_domain(existing)
                if recovered != state:
                    raise RepositoryError(
                        "Accounting state identity exists with different facts."
                    )
                return recovered
            prior = await session.scalar(
                select(PortfolioAccountingStateORM).where(
                    PortfolioAccountingStateORM.portfolio_id == state.portfolio_id
                )
            )
            if prior is not None:
                raise RepositoryError(
                    "Portfolio already has a different durable accounting history."
                )
            session.add(self._state_row(state))
            await session.flush()
            return state

    async def persist_transition(
        self,
        *,
        prior_state: PortfolioAccountingState,
        application: PortfolioTradeApplication,
        trade: Trade,
        context: TradeAccountingContext,
        policy: TradeAccountingPolicy,
    ) -> PortfolioAccountingState:
        async with self._session() as session:
            return await self.persist_transition_in_session(
                session=session,
                prior_state=prior_state,
                application=application,
                trade=trade,
                context=context,
                policy=policy,
            )

    async def persist_transition_in_session(
        self,
        *,
        session: AsyncSession,
        prior_state: PortfolioAccountingState,
        application: PortfolioTradeApplication,
        trade: Trade,
        context: TradeAccountingContext,
        policy: TradeAccountingPolicy,
    ) -> PortfolioAccountingState:
        """Persist an accounting transition inside a caller-owned atomic UoW."""
        transition = application.transition
        resulting = application.state
        self._validate_transition_inputs(
            prior_state, resulting, transition, trade, context, policy
        )
        await self._lock_portfolio(session, prior_state.portfolio_id)
        existing_transition = await session.get(
            PortfolioAccountingTransitionORM, transition.transition_id
        )
        if existing_transition is not None:
            self._assert_transition_row(
                existing_transition, transition, trade, context, policy
            )
            existing_state = await session.get(
                PortfolioAccountingStateORM, resulting.state_id
            )
            if (
                existing_state is None
                or self._state_domain(existing_state) != resulting
            ):
                raise RepositoryError("Exact retry found an incomplete recovery fact.")
            return resulting

        latest = await session.scalar(
            select(PortfolioAccountingStateORM)
            .where(PortfolioAccountingStateORM.portfolio_id == prior_state.portfolio_id)
            .order_by(PortfolioAccountingStateORM.sequence.desc())
            .limit(1)
            .with_for_update()
        )
        if latest is None or self._state_domain(latest) != prior_state:
            raise RepositoryError(
                "Durable latest state differs from transition prior authority."
            )
        session.add(self._state_row(resulting))
        await session.flush()
        await self._before_transition_insert(session, application)
        session.add(
            self._transition_row(
                prior_state, resulting, transition, trade, context, policy
            )
        )
        await session.flush()
        return resulting

    async def load_history(self, portfolio_id: UUID) -> DurableAccountingHistory:
        async with self._session() as session:
            state_rows = (
                await session.scalars(
                    select(PortfolioAccountingStateORM)
                    .where(PortfolioAccountingStateORM.portfolio_id == portfolio_id)
                    .order_by(PortfolioAccountingStateORM.sequence)
                )
            ).all()
            transition_rows = (
                await session.scalars(
                    select(PortfolioAccountingTransitionORM)
                    .where(
                        PortfolioAccountingTransitionORM.portfolio_id == portfolio_id
                    )
                    .order_by(PortfolioAccountingTransitionORM.sequence)
                )
            ).all()
            if not state_rows:
                raise RepositoryError("Portfolio accounting history was not found.")
            states = tuple(self._state_domain(item) for item in state_rows)
            transitions = tuple(self._transition_fact(item) for item in transition_rows)
            for index, fact in enumerate(transitions, start=1):
                if (
                    fact.prior_state_id != states[index - 1].state_id
                    or fact.resulting_state_id != states[index].state_id
                    or fact.transition.prior_state_hash != states[index - 1].state_hash
                    or fact.transition.resulting_state_hash != states[index].state_hash
                ):
                    raise RepositoryError(
                        "Durable accounting transition chain is inconsistent."
                    )
            return DurableAccountingHistory(
                initial_state=states[0],
                latest_state=states[-1],
                states=states,
                transitions=transitions,
            )

    async def recover_snapshot(
        self, portfolio_id: UUID, *, recovered_at: datetime
    ) -> PortfolioRecoverySnapshot:
        history = await self.load_history(portfolio_id)
        return PortfolioRecoverySnapshot.create(
            history.latest_state, recovery_timestamp=recovered_at
        )

    async def replay(self, portfolio_id: UUID) -> PortfolioAccountingState:
        history = await self.load_history(portfolio_id)
        state = history.initial_state
        engine = PortfolioAccountingEngine()
        for fact in history.transitions:
            application = engine.apply_trade(
                prior_state=state,
                trade=fact.trade,
                context=fact.context,
                policy=fact.policy,
            )
            if application.transition != fact.transition:
                raise RepositoryError("Accounting replay transition diverged.")
            state = application.state
        if state != history.latest_state:
            raise RepositoryError("Accounting replay state diverged.")
        return state

    async def _before_transition_insert(
        self, session: AsyncSession, application: PortfolioTradeApplication
    ) -> None:
        """Test seam inside the atomic state/transition transaction."""

    @staticmethod
    async def _lock_portfolio(session: AsyncSession, portfolio_id: UUID) -> None:
        lock_key = int.from_bytes(portfolio_id.bytes[:8], byteorder="big", signed=True)
        await session.scalar(select(func.pg_advisory_xact_lock(lock_key)))

    @staticmethod
    def _validate_transition_inputs(
        prior: PortfolioAccountingState,
        resulting: PortfolioAccountingState,
        transition: PortfolioTradeTransition,
        trade: Trade,
        context: TradeAccountingContext,
        policy: TradeAccountingPolicy,
    ) -> None:
        if (
            prior.portfolio_id != resulting.portfolio_id
            or resulting.sequence != prior.sequence + 1
            or transition.sequence != resulting.sequence
            or transition.prior_state_hash != prior.state_hash
            or transition.resulting_state_hash != resulting.state_hash
            or transition.trade_id != trade.trade_id
            or transition.trade_hash != trade_semantic_hash(trade)
            or transition.accounting_context_hash != context.context_hash
            or resulting.policy_hash != policy.policy_hash
        ):
            raise RepositoryError("Accounting transition inputs are inconsistent.")

    @staticmethod
    def _state_row(state: PortfolioAccountingState) -> PortfolioAccountingStateORM:
        return PortfolioAccountingStateORM(
            state_id=state.state_id,
            portfolio_id=state.portfolio_id,
            sequence=state.sequence,
            state_hash=state.state_hash,
            accounting_timestamp=state.accounting_timestamp,
            policy_id=state.policy_id,
            policy_version=state.policy_version,
            policy_hash=state.policy_hash,
            state_payload=_json_model(state),
        )

    @staticmethod
    def _transition_row(
        prior: PortfolioAccountingState,
        resulting: PortfolioAccountingState,
        transition: PortfolioTradeTransition,
        trade: Trade,
        context: TradeAccountingContext,
        policy: TradeAccountingPolicy,
    ) -> PortfolioAccountingTransitionORM:
        return PortfolioAccountingTransitionORM(
            transition_id=transition.transition_id,
            portfolio_id=prior.portfolio_id,
            sequence=transition.sequence,
            prior_state_id=prior.state_id,
            resulting_state_id=resulting.state_id,
            prior_state_hash=prior.state_hash,
            resulting_state_hash=resulting.state_hash,
            trade_id=trade.trade_id,
            trade_hash=trade_semantic_hash(trade),
            accounting_context_hash=context.context_hash,
            policy_hash=policy.policy_hash,
            transition_hash=transition.transition_hash,
            trade_payload=_json_model(trade),
            context_payload=_json_model(context),
            policy_payload=_json_model(policy),
            transition_payload=_json_model(transition),
        )

    @staticmethod
    def _state_domain(row: PortfolioAccountingStateORM) -> PortfolioAccountingState:
        value = PortfolioAccountingState.model_validate(row.state_payload)
        if (
            row.state_id != value.state_id
            or row.portfolio_id != value.portfolio_id
            or row.sequence != value.sequence
            or row.state_hash != value.state_hash
            or row.policy_hash != value.policy_hash
        ):
            raise RepositoryError("Accounting state columns and payload differ.")
        return value

    @staticmethod
    def _transition_fact(
        row: PortfolioAccountingTransitionORM,
    ) -> DurableAccountingTransitionFact:
        trade = Trade.model_validate(row.trade_payload)
        context = TradeAccountingContext.model_validate(row.context_payload)
        policy = TradeAccountingPolicy.model_validate(row.policy_payload)
        transition = PortfolioTradeTransition.model_validate(row.transition_payload)
        SQLAlchemyPortfolioAccountingStateRepository._assert_transition_row(
            row, transition, trade, context, policy
        )
        return DurableAccountingTransitionFact(
            portfolio_id=row.portfolio_id,
            sequence=row.sequence,
            prior_state_id=row.prior_state_id,
            resulting_state_id=row.resulting_state_id,
            trade=trade,
            context=context,
            policy=policy,
            transition=transition,
        )

    @staticmethod
    def _assert_transition_row(
        row: PortfolioAccountingTransitionORM,
        transition: PortfolioTradeTransition,
        trade: Trade,
        context: TradeAccountingContext,
        policy: TradeAccountingPolicy,
    ) -> None:
        if (
            row.transition_id != transition.transition_id
            or row.sequence != transition.sequence
            or row.transition_hash != transition.transition_hash
            or row.trade_id != trade.trade_id
            or row.trade_hash != trade_semantic_hash(trade)
            or row.accounting_context_hash != context.context_hash
            or row.policy_hash != policy.policy_hash
            or row.prior_state_hash != transition.prior_state_hash
            or row.resulting_state_hash != transition.resulting_state_hash
        ):
            raise RepositoryError("Accounting transition columns and payload differ.")


def _json_model(value: BaseModel) -> dict[str, object]:
    return cast(dict[str, object], json.loads(value.model_dump_json()))
