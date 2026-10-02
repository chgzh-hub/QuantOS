"""Services and durable BrokerAdapter path for the simulated paper venue."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from quantos.execution.broker_fill import BrokerFillEvent
from quantos.execution.broker_submission import (
    BrokerAdapterIdentity,
    BrokerLookupStatus,
    BrokerStatusLookup,
    BrokerSubmissionRequest,
    BrokerSubmissionResult,
    BrokerSubmissionStatus,
)
from quantos.execution.paper import (
    PaperAccount,
    PaperErrorCode,
    PaperExecutionScenario,
    PaperRandomnessPolicy,
    PaperSimulationError,
    PaperVenueIdentity,
    paper_broker_order_id,
)
from quantos.execution.paper_execution_models import (
    PaperExecutionModelEngineV2,
    PaperExecutionOutcomeV2,
    PaperExecutionPolicyV2,
    PaperExecutionScenarioV2,
    PaperMarketContextSequence,
    PaperMarketContextV2,
    PaperMarketDataAuthority,
    PaperMarketFreshnessPolicy,
)
from quantos.execution.paper_venue import (
    PaperVenueError,
    PaperVenueErrorCode,
    PaperVenueFill,
    PaperVenueIntegrityChecker,
    PaperVenueLocalFacts,
    PaperVenueOrder,
    PaperVenueReadinessEvaluation,
    PaperVenueReconciliation,
    PaperVenueRecoveryPlan,
    PaperVenueSession,
    PaperVenueSessionAudit,
    PaperVenueSessionStatus,
    PaperVenueSnapshot,
)
from quantos.persistence.repositories.paper_venue import (
    SQLAlchemyPaperVenueRepository,
)


class PaperVenueSessionService:
    def __init__(self, repository: SQLAlchemyPaperVenueRepository) -> None:
        self._repository = repository

    async def open(
        self,
        *,
        venue: PaperVenueIdentity,
        account: PaperAccount,
        execution_policy: PaperExecutionPolicyV2,
        execution_model_set_hash: str,
        market_authority: PaperMarketDataAuthority,
        randomness: PaperRandomnessPolicy,
        scenario_authority: str,
        opened_at: datetime,
    ) -> PaperVenueSession:
        if (
            account.venue_identity_hash != venue.venue_hash
            or execution_policy.model_set_hash != execution_model_set_hash
            or market_authority.authority_hash == "0" * 64
            or randomness.randomness_hash == "0" * 64
        ):
            raise PaperVenueError(
                PaperVenueErrorCode.PAPER_VENUE_SESSION_AUTHORITY_MISMATCH
            )
        value = PaperVenueSession.open(
            venue_identity_hash=venue.venue_hash,
            paper_account_hash=account.account_hash,
            execution_policy_hash=execution_policy.policy_hash,
            execution_model_set_hash=execution_model_set_hash,
            market_data_authority_hash=market_authority.authority_hash,
            randomness_policy_hash=randomness.randomness_hash,
            scenario_authority=scenario_authority,
            opened_at=opened_at,
        )
        return await self._repository.open_session(value)

    async def close(
        self, session_id: UUID, *, closed_at: datetime
    ) -> PaperVenueSession:
        return await self._repository.close_session(session_id, closed_at=closed_at)


class DurablePaperBrokerAdapter:
    """Restart-safe SIMULATION adapter backed by durable venue facts."""

    def __init__(
        self,
        *,
        repository: SQLAlchemyPaperVenueRepository,
        session: PaperVenueSession,
        venue: PaperVenueIdentity,
        account: PaperAccount,
        base_scenario: PaperExecutionScenario,
        model_engine: PaperExecutionModelEngineV2,
    ) -> None:
        if (
            session.status is not PaperVenueSessionStatus.OPEN
            or session.venue_identity_hash != venue.venue_hash
            or session.paper_account_hash != account.account_hash
            or session.scenario_authority != base_scenario.scenario_hash
        ):
            raise PaperVenueError(
                PaperVenueErrorCode.PAPER_VENUE_SESSION_AUTHORITY_MISMATCH
            )
        self.repository = repository
        self.session = session
        self.venue = venue
        self.account = account
        self.base_scenario = base_scenario
        self.model_engine = model_engine
        self._identity = venue.broker_adapter_identity()

    @property
    def identity(self) -> BrokerAdapterIdentity:
        return self._identity

    async def submit_order(
        self, request: BrokerSubmissionRequest
    ) -> BrokerSubmissionResult:
        if request.adapter_identity_hash != self.identity.identity_hash:
            raise PaperSimulationError(PaperErrorCode.PAPER_VENUE_MISMATCH)
        venue_order_id = paper_broker_order_id(
            request.client_order_id,
            self.venue,
            self.base_scenario,
            session_id=self.session.session_id,
        )
        order = PaperVenueOrder.accepted(
            session=self.session,
            request=request,
            venue_order_id=venue_order_id,
            accepted_at=self.base_scenario.fixture_timestamp,
        )
        persisted = await self.repository.submit_order(order)
        return BrokerSubmissionResult.create(
            request=request,
            status=BrokerSubmissionStatus.SUBMITTED,
            broker_order_id=persisted.venue_order_id,
            accepted_at=persisted.accepted_at,
            reason_code="PAPER_DURABLE_ENGINEERING_ACCEPT",
            adapter_identity_hash=self.identity.identity_hash,
        )

    async def get_order_status(self, client_order_id: str) -> BrokerStatusLookup:
        order = await self.repository.get_order_by_client(
            self.session.session_id, client_order_id
        )
        return BrokerStatusLookup.create(
            client_order_id=client_order_id,
            status=BrokerLookupStatus.NOT_FOUND
            if order is None
            else BrokerLookupStatus.FOUND_ACCEPTED,
            broker_order_id=None if order is None else order.venue_order_id,
            strong_not_found=order is None,
            reason_code="PAPER_DURABLE_STRONG_NOT_FOUND"
            if order is None
            else "PAPER_DURABLE_FOUND_ACCEPTED",
            observed_at=self.base_scenario.fixture_timestamp,
            adapter_identity_hash=self.identity.identity_hash,
        )

    async def cancel_order(self, client_order_id: str) -> None:
        await self.repository.cancel_order(
            session_id=self.session.session_id,
            client_order_id=client_order_id,
            cancelled_at=self.base_scenario.fixture_timestamp,
        )

    async def generate_and_persist_fill(
        self,
        *,
        request: BrokerSubmissionRequest,
        context: PaperMarketContextV2,
        freshness: PaperMarketFreshnessPolicy,
        authority: PaperMarketDataAuthority,
        policy: PaperExecutionPolicyV2,
        scenario: PaperExecutionScenarioV2,
        sequence: PaperMarketContextSequence,
        remaining_quantity: Decimal,
        fill_sequence: int,
    ) -> PaperExecutionOutcomeV2:
        if (
            policy.policy_hash != self.session.execution_policy_hash
            or self.model_engine.model_set.model_set_hash
            != self.session.execution_model_set_hash
            or authority.authority_hash != self.session.market_data_authority_hash
            or scenario.randomness_policy_hash != self.session.randomness_policy_hash
        ):
            raise PaperVenueError(
                PaperVenueErrorCode.PAPER_VENUE_SESSION_AUTHORITY_MISMATCH
            )
        order = await self.repository.get_order_by_client(
            self.session.session_id, request.client_order_id
        )
        if order is None:
            raise PaperVenueError(PaperVenueErrorCode.PAPER_VENUE_ORDER_NOT_FOUND)
        outcome = self.model_engine.evaluate(
            request=request,
            broker_order_id=order.venue_order_id,
            adapter=self.identity,
            context=context,
            freshness=freshness,
            authority=authority,
            policy=policy,
            scenario=scenario,
            sequence=sequence,
            remaining_quantity=remaining_quantity,
            fill_sequence=fill_sequence,
        )
        if outcome.fill is not None:
            durable_fill = PaperVenueFill.create(
                session=self.session,
                order=order,
                fill=outcome.fill,
                provenance=outcome.provenance,
            )
            await self.repository.append_fill(durable_fill)
        return outcome

    async def reemit_existing_fill(self, broker_fill_id: str) -> BrokerFillEvent:
        snapshot = await self.repository.snapshot(self.session.session_id)
        fill = next(
            (item for item in snapshot.fills if item.broker_fill_id == broker_fill_id),
            None,
        )
        if fill is None:
            raise PaperVenueError(PaperVenueErrorCode.PAPER_VENUE_ORDER_NOT_FOUND)
        order = next(
            item
            for item in snapshot.orders
            if item.venue_order_id == fill.venue_order_id
        )
        return BrokerFillEvent.create(
            adapter=self.identity,
            client_order_id=order.client_order_id,
            broker_order_id=order.venue_order_id,
            broker_fill_id=fill.broker_fill_id,
            order_id=order.local_order_id,
            symbol=order.symbol,
            side=order.side,
            fill_quantity=fill.fill_quantity,
            fill_price=fill.fill_price,
            commission=fill.commission,
            fill_timestamp=fill.execution_timestamp,
            received_at=fill.execution_timestamp,
            broker_sequence=fill.sequence,
        )


class PaperVenueRecoveryService:
    def __init__(self, repository: SQLAlchemyPaperVenueRepository) -> None:
        self._repository = repository
        self._integrity = PaperVenueIntegrityChecker()

    async def inspect(
        self,
        session_id: object,
        *,
        local: PaperVenueLocalFacts,
    ) -> tuple[
        PaperVenueSnapshot,
        PaperVenueReconciliation,
        PaperVenueRecoveryPlan,
        PaperVenueReadinessEvaluation,
        PaperVenueSessionAudit,
    ]:
        from uuid import UUID

        if not isinstance(session_id, UUID):
            raise PaperVenueError(
                PaperVenueErrorCode.PAPER_VENUE_SESSION_AUTHORITY_MISMATCH
            )
        snapshot = await self._repository.snapshot(session_id)
        self._integrity.validate(snapshot)
        reconciliation = PaperVenueReconciliation.compare(snapshot, local)
        plan = PaperVenueRecoveryPlan.create(snapshot, local, reconciliation)
        readiness = PaperVenueReadinessEvaluation.create(
            session=snapshot.session,
            database_available=True,
            repository_healthy=True,
            replay_consistent=True,
            reconciliation=reconciliation,
        )
        audit = PaperVenueSessionAudit.create(
            snapshot, plan=plan, reconciliation=reconciliation
        )
        return snapshot, reconciliation, plan, readiness, audit
