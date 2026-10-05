"""TEST_ONLY feed fixture; never imported by production provider selection."""

from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from quantos.execution.paper_feed_models import (
    AllowlistStatus,
    FeedInstrument,
    OperationalPaperBar,
    OperationalPaperQuote,
    PaperFeedAuthorityBinding,
    PaperInstrumentAllowlist,
    PaperMarketDataProviderIdentity,
    PaperMarketFeedAuditRecord,
    PaperMarketFeedOutagePolicy,
    PaperMarketFeedSession,
)
from quantos.execution.paper_feed_service import PaperFeedStore, PaperMarketFeedService
from quantos.governance.paper_activation import OperationalPaperMarketDataAuthority

NOW = datetime(2000, 1, 3, 12, tzinfo=timezone.utc)
INSTRUMENT = FeedInstrument(
    instrument_id=UUID(int=902), symbol="TEST_FEED", exchange="TEST_EXCHANGE"
)


class FakeOperationalPaperMarketDataProvider:
    """Contract fixture, not proof of any real operational capability."""

    def __init__(self, identity: PaperMarketDataProviderIdentity) -> None:
        assert identity.environment == "TEST_ONLY"
        self.identity = identity
        self.connected = False
        self.fail_connect = False
        self.subscriptions: tuple[FeedInstrument, ...] = ()

    @property
    def capabilities(self) -> PaperMarketDataProviderIdentity:
        return self.identity

    async def connect(self) -> None:
        if self.fail_connect:
            raise RuntimeError("TEST_ONLY transport failure")
        self.connected = True

    async def disconnect(self) -> None:
        self.connected = False

    async def health(self) -> bool:
        return self.connected

    async def subscribe(self, instruments: tuple[FeedInstrument, ...]) -> None:
        assert all(i in self.identity.supported_instruments for i in instruments)
        self.subscriptions = instruments

    async def unsubscribe(self, instruments: tuple[FeedInstrument, ...]) -> None:
        self.subscriptions = tuple(
            i for i in self.subscriptions if i not in instruments
        )

    async def get_latest_quote(
        self, instrument: FeedInstrument
    ) -> OperationalPaperQuote | None:
        return None

    async def get_latest_bar(
        self, instrument: FeedInstrument
    ) -> OperationalPaperBar | None:
        return None


class MemoryFeedStore:
    """Test-only transaction double; PostgreSQL behavior tested separately."""

    def __init__(self) -> None:
        self.scopes: dict[str, PaperInstrumentAllowlist] = {}
        self.sessions: dict[UUID, PaperMarketFeedSession] = {}
        self.records: list[PaperMarketFeedAuditRecord] = []
        self.fail_append = False

    async def save_allowlist(self, scope: PaperInstrumentAllowlist) -> None:
        self.scopes[scope.content_hash] = scope

    async def get_allowlist(self, allowlist_hash: str) -> PaperInstrumentAllowlist:
        return self.scopes[allowlist_hash]

    async def create_session(self, session: PaperMarketFeedSession) -> None:
        self.sessions[session.feed_session_id] = session

    async def load_session(self, session_id: UUID) -> PaperMarketFeedSession:
        return self.sessions[session_id]

    async def audits(self, session_id: UUID) -> tuple[PaperMarketFeedAuditRecord, ...]:
        return tuple(r for r in self.records if r.feed_session_id == session_id)

    async def append(
        self,
        before: PaperMarketFeedSession,
        after: PaperMarketFeedSession,
        audit: PaperMarketFeedAuditRecord,
    ) -> None:
        if self.fail_append:
            raise RuntimeError("TEST_ONLY persistence failure")
        assert self.sessions[before.feed_session_id] == before
        self.records.append(audit)
        self.sessions[before.feed_session_id] = after


class FeedFixture:
    def __init__(self, store: PaperFeedStore | None = None) -> None:
        self.identity = PaperMarketDataProviderIdentity(
            provider_id="TEST_ONLY_FAKE",
            provider_version="1",
            environment="TEST_ONLY",
            supported_instruments=(INSTRUMENT,),
            supported_schemas=("QUOTE_V1", "BAR_V1"),
            supported_timeframes=("1m",),
        )
        self.scope = PaperInstrumentAllowlist(
            allowlist_id=uuid4(),
            version="1",
            status=AllowlistStatus.APPROVED_FOR_SCOPE_CONFIGURATION,
            environment="TEST_ONLY",
            instruments=(INSTRUMENT,),
            effective_from=NOW,
            operator_reference="TEST_ONLY_OPERATOR",
            policy_hash="1" * 64,
            model_hash="2" * 64,
        )
        self.policy = PaperMarketFeedOutagePolicy(
            version="TEST_ONLY_1",
            stale_threshold_seconds=10,
            disconnect_threshold_seconds=20,
        )
        self.authority = OperationalPaperMarketDataAuthority.define_contract(
            version="TEST_ONLY_1",
            instrument_allowlist_hash=self.scope.content_hash,
            source_identity=self.identity.provider_id,
            provenance_hash="3" * 64,
        )
        self.binding = PaperFeedAuthorityBinding(
            authority_hash=self.authority.authority_hash,
            provider_hash=self.identity.content_hash,
            allowlist_hash=self.scope.content_hash,
            outage_policy_hash=self.policy.content_hash,
        )
        self.session = PaperMarketFeedSession(
            provider=self.identity, binding=self.binding, opened_at=NOW
        )
        self.provider = FakeOperationalPaperMarketDataProvider(self.identity)
        self.store = store if store is not None else MemoryFeedStore()
        self.service = self.new_service(self.session)

    def new_service(self, session: PaperMarketFeedSession) -> PaperMarketFeedService:
        return PaperMarketFeedService(
            provider=self.provider,
            authority=self.authority,
            scope=self.scope,
            policy=self.policy,
            session=session,
            store=self.store,
        )

    async def start(self) -> None:
        await self.store.save_allowlist(self.scope)
        await self.store.create_session(self.session)
        await self.service.connect(NOW)

    def quote(self, **changes: Any) -> OperationalPaperQuote:
        values: dict[str, Any] = dict(
            instrument=INSTRUMENT,
            timestamp=NOW,
            received_at=NOW,
            provider_hash=self.identity.content_hash,
            authority_hash=self.authority.authority_hash,
            message_id="TEST_ONLY_MESSAGE_1",
            sequence=1,
            source_hash="4" * 64,
            bid="100",
            ask="101",
            bid_size="2",
            ask_size="3",
        )
        values.update(changes)
        return OperationalPaperQuote.model_validate(values)

    def bar(self, **changes: Any) -> OperationalPaperBar:
        values = self.quote().model_dump(
            exclude={"content_hash", "bid", "ask", "bid_size", "ask_size", "schema_id"}
        )
        values.update(
            timeframe="1m", open="100", high="102", low="99", close="101", volume="5"
        )
        values.update(changes)
        return OperationalPaperBar.model_validate(values)
