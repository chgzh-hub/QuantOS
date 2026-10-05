"""Fail-closed feed lifecycle; never submits, matches, fills or changes orders."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Protocol
from uuid import UUID

from pydantic import ValidationError

from quantos.core.time import require_timezone_aware
from quantos.execution.paper_feed_models import (
    FeedConnectionState as Connection,
)
from quantos.execution.paper_feed_models import (
    FeedErrorCode as Code,
)
from quantos.execution.paper_feed_models import (
    FeedEvent,
    FeedInstrument,
    MarketFact,
    OperationalPaperBar,
    OperationalPaperMarketContext,
    OperationalPaperQuote,
    PaperFeedError,
    PaperInstrumentAllowlist,
    PaperInstrumentScopeValidator,
    PaperMarketFeedAuditRecord,
    PaperMarketFeedOutagePolicy,
    PaperMarketFeedRecoveryPlan,
    PaperMarketFeedSession,
    is_stale,
)
from quantos.execution.paper_feed_provider import OperationalPaperMarketDataProvider
from quantos.governance.paper_activation import OperationalPaperMarketDataAuthority


class PaperFeedStore(Protocol):
    async def save_allowlist(self, scope: PaperInstrumentAllowlist) -> None: ...

    async def get_allowlist(self, allowlist_hash: str) -> PaperInstrumentAllowlist: ...

    async def create_session(self, session: PaperMarketFeedSession) -> None: ...

    async def load_session(self, session_id: UUID) -> PaperMarketFeedSession: ...

    async def audits(
        self, session_id: UUID
    ) -> tuple[PaperMarketFeedAuditRecord, ...]: ...

    async def append(
        self,
        before: PaperMarketFeedSession,
        after: PaperMarketFeedSession,
        audit: PaperMarketFeedAuditRecord,
    ) -> None: ...


class PaperMarketFeedService:
    """Serialized lifecycle with audit-before-publication and live connection latch."""

    def __init__(
        self,
        *,
        provider: OperationalPaperMarketDataProvider | None,
        authority: OperationalPaperMarketDataAuthority,
        scope: PaperInstrumentAllowlist | None,
        policy: PaperMarketFeedOutagePolicy,
        session: PaperMarketFeedSession,
        store: PaperFeedStore,
    ) -> None:
        self.provider = provider
        self.authority = OperationalPaperMarketDataAuthority.model_validate_json(
            authority.model_dump_json()
        )
        self.scope = scope
        self.policy = PaperMarketFeedOutagePolicy.model_validate_json(
            policy.model_dump_json()
        )
        self.session = PaperMarketFeedSession.model_validate_json(
            session.model_dump_json()
        )
        self.store = store
        self._connected = False  # Never trust the persisted connection field.
        self._audit_failed = False
        self._gap = False
        self._needs_fresh = True
        self._last_clock = session.opened_at
        self._seen: dict[str, str] = {}
        self._latest: dict[tuple[UUID, str], MarketFact] = {}
        self._fresh_keys: set[tuple[UUID, str]] = set()
        self._lock = asyncio.Lock()

    def _clock(self, now: datetime) -> datetime:
        now = require_timezone_aware(now)
        if now < self._last_clock:
            raise PaperFeedError(Code.OUT_OF_ORDER)
        self._last_clock = now
        return now

    def _validate_binding(self, now: datetime, instrument: FeedInstrument) -> None:
        if self.provider is None or self.scope is None:
            raise PaperFeedError(Code.NOT_CONFIGURED)
        identity = self.provider.identity
        if (
            identity != self.session.provider
            or self.provider.capabilities != identity
            or identity.content_hash != self.session.binding.provider_hash
        ):
            raise PaperFeedError(Code.PROVIDER_MISMATCH)
        if (
            self.authority.authority_hash != self.session.binding.authority_hash
            or self.authority.source_identity != identity.provider_id
            or self.authority.instrument_allowlist_hash != self.scope.content_hash
        ):
            raise PaperFeedError(Code.AUTHORITY_MISMATCH)
        PaperInstrumentScopeValidator.validate(
            self.scope,
            identity,
            self.session.binding,
            self.policy,
            now,
            instrument,
            execution_policy_hash=self.scope.policy_hash,
            model_hash=self.scope.model_hash,
            market_authority_hash=self.authority.authority_hash,
        )

    async def _durable_scope(self) -> None:
        if self.scope is None:
            raise PaperFeedError(Code.NOT_CONFIGURED)
        try:
            durable = await self.store.get_allowlist(self.scope.content_hash)
        except Exception:
            raise PaperFeedError(Code.AUDIT_FAILURE) from None
        if durable != self.scope:
            raise PaperFeedError(Code.SCOPE_MISMATCH)

    async def _transition(
        self,
        event: FeedEvent,
        now: datetime,
        *,
        reason: Code | None = None,
        fact: MarketFact | None = None,
        **updates: object,
    ) -> None:
        before = self.session
        values = before.model_dump(mode="python", exclude={"content_hash"})
        values.update(updates)
        values["revision"] = before.revision + 1
        after = PaperMarketFeedSession.model_validate(values)
        audit = PaperMarketFeedAuditRecord(
            feed_session_id=before.feed_session_id,
            revision=after.revision,
            provider_hash=before.provider.content_hash,
            binding=before.binding,
            event=event,
            previous_session_hash=before.content_hash,
            session_hash=after.content_hash,
            before_health=before.connection_state,
            after_health=after.connection_state,
            before_readiness=before.status,
            after_readiness=after.status,
            timestamp=now,
            reason=reason,
            fact=fact,
        )
        try:
            await self.store.append(before, after, audit)
        except Exception:
            self._audit_failed = True
            self._needs_fresh = True
            raise PaperFeedError(Code.AUDIT_FAILURE) from None
        self.session = after

    async def connect(self, now: datetime, *, reconnect: bool = False) -> None:
        async with self._lock:
            now = self._clock(now)
            if self.session.connection_state == Connection.CLOSED or self._audit_failed:
                raise PaperFeedError(Code.DISCONNECTED)
            if self._connected:
                raise PaperFeedError(Code.SEQUENCE_CONFLICT)
            if (
                self.scope is None
                or not self.scope.instruments
                or self.provider is None
            ):
                raise PaperFeedError(Code.NOT_CONFIGURED)
            for instrument in self.scope.instruments:
                self._validate_binding(now, instrument)
            self._needs_fresh = True
            self._fresh_keys.clear()
            await self._durable_scope()
            await self._transition(
                FeedEvent.RECONNECTING if reconnect else FeedEvent.CONNECT_REQUESTED,
                now,
                connection_state=Connection.RECONNECTING
                if reconnect
                else Connection.CONNECTING,
                status="NOT_READY",
                reconnect_count=self.session.reconnect_count + int(reconnect),
            )
            try:
                await self.provider.connect()
                if not await self.provider.health():
                    raise PaperFeedError(Code.CONNECTION_FAILED)
                for instrument in self.scope.instruments:
                    self._validate_binding(now, instrument)
                await self.provider.subscribe(self.scope.instruments)
            except Exception:
                self._connected = False
                try:
                    await self.provider.disconnect()
                except Exception:
                    pass  # Readiness stays blocked; provider errors stay private.
                await self._transition(
                    FeedEvent.DISCONNECTED,
                    now,
                    connection_state=Connection.FAILED,
                    status="NOT_READY",
                    reason=Code.CONNECTION_FAILED,
                )
                raise PaperFeedError(Code.CONNECTION_FAILED) from None
            self._connected = True
            await self._transition(
                FeedEvent.RECONNECTED if reconnect else FeedEvent.CONNECTED,
                now,
                connection_state=Connection.CONNECTED,
                last_healthy_at=now,
            )
            await self._transition(
                FeedEvent.SUBSCRIBED, now, subscriptions=self.scope.instruments
            )

    async def disconnect(self, now: datetime, *, close: bool = False) -> None:
        async with self._lock:
            now = self._clock(now)
            self._connected = False
            self._needs_fresh = True
            self._fresh_keys.clear()
            if self.provider is not None:
                try:
                    await self.provider.unsubscribe(self.session.subscriptions)
                    await self.provider.disconnect()
                except Exception:
                    # Persist failure without exposing provider error text.
                    await self._transition(
                        FeedEvent.DISCONNECTED,
                        now,
                        connection_state=Connection.FAILED,
                        status="NOT_READY",
                        reason=Code.CONNECTION_FAILED,
                    )
                    raise PaperFeedError(Code.CONNECTION_FAILED) from None
            await self._transition(
                FeedEvent.CLOSED if close else FeedEvent.DISCONNECTED,
                now,
                connection_state=Connection.CLOSED
                if close
                else Connection.DISCONNECTED,
                status="CLOSED" if close else "NOT_READY",
                subscriptions=(),
            )

    async def health(self) -> bool:
        if not self._connected or self.provider is None or self._audit_failed:
            return False
        try:
            return await self.provider.health()
        except Exception:
            return False

    async def _reject(self, code: Code, now: datetime) -> None:
        self._needs_fresh = True
        self._fresh_keys.clear()
        if code == Code.SEQUENCE_GAP:
            self._gap = True
        await self._transition(
            FeedEvent.STALE_DETECTED if code == Code.STALE else FeedEvent.DATA_REJECTED,
            now,
            connection_state=Connection.DEGRADED,
            status="RECOVERY_REQUIRED" if self._gap else "NOT_READY",
            reason=code,
        )

    async def ingest(
        self, fact: MarketFact, now: datetime
    ) -> OperationalPaperMarketContext | None:
        async with self._lock:
            now = self._clock(now)
            try:
                # A forged model_copy must not bypass the normalizer.
                fact = type(fact).model_validate_json(fact.model_dump_json())
            except (ValidationError, ValueError):
                await self._reject(Code.SCHEMA_INVALID, now)
                raise PaperFeedError(Code.SCHEMA_INVALID) from None
            try:
                await self._fact_gate(fact, now)
                previous_hash = self._seen.get(fact.message_id)
                if previous_hash is not None:
                    if previous_hash != fact.message_payload_hash:
                        raise PaperFeedError(Code.SEQUENCE_CONFLICT)
                    return None  # Idempotency never repairs stale/reconnect readiness.
                key = (fact.instrument.instrument_id, fact.schema_id)
                previous = self._latest.get(key)
                if previous is not None:
                    if (
                        fact.sequence <= previous.sequence
                        or fact.timestamp < previous.timestamp
                    ):
                        raise PaperFeedError(Code.OUT_OF_ORDER)
                    if fact.sequence != previous.sequence + 1:
                        raise PaperFeedError(Code.SEQUENCE_GAP)
                if self._gap:
                    raise PaperFeedError(Code.SEQUENCE_GAP)
            except PaperFeedError as error:
                await self._reject(error.code, now)
                raise
            refreshed = self._fresh_keys | {key}
            all_instruments_fresh = all(
                any(k[0] == i.instrument_id for k in refreshed)
                for i in self.session.subscriptions
            )
            await self._transition(
                FeedEvent.DATA_ACCEPTED,
                now,
                fact=fact,
                connection_state=Connection.CONNECTED,
                last_message_at=fact.received_at,
                last_healthy_at=now,
                status="READY" if all_instruments_fresh else "NOT_READY",
            )
            self._seen[fact.message_id] = fact.message_payload_hash
            self._latest[key] = fact
            self._fresh_keys.add(key)
            self._needs_fresh = not all_instruments_fresh
            return self._context(fact, now)

    async def _fact_gate(self, fact: MarketFact, now: datetime) -> None:
        if not await self.health():
            raise PaperFeedError(Code.DISCONNECTED)
        await self._durable_scope()
        self._validate_binding(now, fact.instrument)
        if fact.instrument not in self.session.subscriptions:
            raise PaperFeedError(Code.SCOPE_MISMATCH)
        if fact.provider_hash != self.session.provider.content_hash:
            raise PaperFeedError(Code.PROVIDER_MISMATCH)
        if fact.authority_hash != self.authority.authority_hash:
            raise PaperFeedError(Code.AUTHORITY_MISMATCH)
        if fact.schema_id not in self.session.provider.supported_schemas:
            raise PaperFeedError(Code.SCHEMA_INVALID)
        if (
            isinstance(fact, OperationalPaperBar)
            and fact.timeframe not in self.session.provider.supported_timeframes
        ):
            raise PaperFeedError(Code.SCHEMA_INVALID)
        if fact.timestamp > now or fact.received_at > now:
            raise PaperFeedError(Code.FUTURE_DATA)
        if is_stale(fact, now, self.policy):
            raise PaperFeedError(Code.STALE)

    def _context(
        self, fact: MarketFact, now: datetime
    ) -> OperationalPaperMarketContext:
        return OperationalPaperMarketContext(
            fact=fact,
            binding=self.session.binding,
            feed_session_id=self.session.feed_session_id,
            session_revision=self.session.revision,
            environment=self.session.provider.environment,
            validated_at=now,
        )

    async def context_for_matching(
        self,
        instrument: FeedInstrument,
        schema: str,
        now: datetime,
    ) -> OperationalPaperMarketContext:
        async with self._lock:
            now = self._clock(now)
            fact = self._latest.get((instrument.instrument_id, schema))
            if (
                self._needs_fresh
                or self._gap
                or fact is None
                or (instrument.instrument_id, schema) not in self._fresh_keys
            ):
                raise PaperFeedError(Code.DISCONNECTED)
            try:
                await self._fact_gate(fact, now)
                if (
                    self.session.last_healthy_at is None
                    or now - self.session.last_healthy_at
                    > timedelta(seconds=self.policy.disconnect_threshold_seconds)
                ):
                    raise PaperFeedError(Code.DISCONNECTED)
            except PaperFeedError as error:
                await self._reject(error.code, now)
                raise
            return self._context(fact, now)

    async def readiness(self, now: datetime) -> bool:
        if (
            self.scope is None
            or not self.session.subscriptions
            or self._needs_fresh
            or self._gap
        ):
            return False
        for instrument in self.session.subscriptions:
            candidates = [
                key
                for key in self._latest
                if key[0] == instrument.instrument_id and key in self._fresh_keys
            ]
            if not candidates:
                return False
            try:
                await self.context_for_matching(instrument, candidates[-1][1], now)
            except PaperFeedError:
                return False
        return True

    async def recover(self) -> PaperMarketFeedRecoveryPlan:
        """Reload semantic state only. No automatic provider reconnect or actions."""
        async with self._lock:
            self._connected = False
            self._needs_fresh = True
            self.session = await self.store.load_session(self.session.feed_session_id)
            self.scope = await self.store.get_allowlist(
                self.session.binding.allowlist_hash
            )
            records = await self.store.audits(self.session.feed_session_id)
            self._latest.clear()
            self._seen.clear()
            last: MarketFact | None = None
            for record in records:
                if record.reason == Code.SEQUENCE_GAP:
                    self._gap = True
                if record.event == FeedEvent.DATA_ACCEPTED and record.fact is not None:
                    last = record.fact
                    self._latest[(last.instrument.instrument_id, last.schema_id)] = last
                    self._seen[last.message_id] = last.message_payload_hash
            if records:
                self._last_clock = records[-1].timestamp
            return PaperMarketFeedRecoveryPlan(
                session=self.session,
                last_valid_fact=last,
                gap_state="GAP" if self._gap else "NO_KNOWN_GAP",
            )

    async def ingest_payload(
        self, schema: str, payload: object, now: datetime
    ) -> OperationalPaperMarketContext | None:
        """Typed normalization without retaining raw payloads or validation reprs."""
        try:
            if schema == "QUOTE_V1":
                fact: MarketFact = OperationalPaperQuote.model_validate(payload)
            elif schema == "BAR_V1":
                fact = OperationalPaperBar.model_validate(payload)
            else:
                raise ValueError("unsupported schema")
        except (ValidationError, ValueError):
            async with self._lock:
                await self._reject(Code.SCHEMA_INVALID, self._clock(now))
            raise PaperFeedError(Code.SCHEMA_INVALID) from None
        return await self.ingest(fact, now)
