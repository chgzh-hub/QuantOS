"""Additional safety regressions outside the fixed scenario registry."""

import asyncio
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

from quantos.execution.paper_feed_models import (
    FeedInstrument,
    PaperFeedAuthorityBinding,
    PaperFeedError,
    PaperInstrumentAllowlist,
    PaperMarketDataProviderIdentity,
    PaperMarketFeedSession,
)
from quantos.governance.paper_activation import OperationalPaperMarketDataAuthority
from quantos.governance.paper_feed_scope import (
    SCENARIOS,
    M6PaperFeedScopeArtifactSet,
    create_m6_feed_scope_artifacts,
    evaluation_from_junit,
)
from tests.unit.governance.paper_feed_fixtures import (
    INSTRUMENT,
    NOW,
    FakeOperationalPaperMarketDataProvider,
    FeedFixture,
)


def test_multiscope_reconnect_requires_each_instrument() -> None:
    async def run() -> None:
        f = FeedFixture()
        other = FeedInstrument(
            instrument_id=uuid4(), symbol="TEST_OTHER", exchange="TEST_EXCHANGE"
        )
        f.identity = PaperMarketDataProviderIdentity.model_validate(
            {
                **f.identity.model_dump(exclude={"content_hash"}),
                "supported_instruments": (INSTRUMENT, other),
            }
        )
        f.scope = PaperInstrumentAllowlist.model_validate(
            {
                **f.scope.model_dump(exclude={"content_hash"}),
                "instruments": (INSTRUMENT, other),
            }
        )
        f.authority = OperationalPaperMarketDataAuthority.define_contract(
            version="TEST_ONLY_1",
            instrument_allowlist_hash=f.scope.content_hash,
            source_identity=f.identity.provider_id,
            provenance_hash="3" * 64,
        )
        f.binding = PaperFeedAuthorityBinding(
            authority_hash=f.authority.authority_hash,
            provider_hash=f.identity.content_hash,
            allowlist_hash=f.scope.content_hash,
            outage_policy_hash=f.policy.content_hash,
        )
        f.session = PaperMarketFeedSession(
            provider=f.identity, binding=f.binding, opened_at=NOW
        )
        f.provider = FakeOperationalPaperMarketDataProvider(f.identity)
        f.service = f.new_service(f.session)
        await f.start()
        await f.service.ingest(f.quote(), NOW)
        assert not await f.service.readiness(NOW)
        await f.service.ingest(f.quote(instrument=other, message_id="OTHER_1"), NOW)
        assert await f.service.readiness(NOW)
        await f.service.disconnect(NOW)
        await f.service.connect(NOW, reconnect=True)
        await f.service.ingest(f.quote(message_id="TEST_2", sequence=2), NOW)
        assert not await f.service.readiness(NOW)
        with pytest.raises(PaperFeedError):
            await f.service.context_for_matching(other, "QUOTE_V1", NOW)
        await f.service.ingest(
            f.quote(instrument=other, message_id="OTHER_2", sequence=2), NOW
        )
        assert await f.service.readiness(NOW)

    asyncio.run(run())


def test_artifact_evidence_parser_and_bundle(tmp_path: Path) -> None:
    # Parser fixture only; final milestone evidence comes from an actual pytest run.
    xml = (
        "<testsuites><testsuite>"
        + "".join(
            f'<testcase classname="tests.unit.governance.test_paper_feed" '
            f'name="test_feed_scenario[{s}]"/>'
            for s in SCENARIOS
        )
        + "".join(
            '<testcase classname="tests.integration.persistence.test_paper_feed" '
            f'name="{n}"/>'
            for n in ("test_feed_migration", "test_restart", "test_atomic_audit")
        )
        + "</testsuite></testsuites>"
    )
    path = tmp_path / "parser_fixture.xml"
    path.write_text(xml)
    bundle = create_m6_feed_scope_artifacts(evaluation_from_junit(path))
    saved = tmp_path / "test_only_artifacts.json"
    saved.write_text(bundle.model_dump_json())
    assert M6PaperFeedScopeArtifactSet.model_validate_json(saved.read_text()) == bundle
    assert create_m6_feed_scope_artifacts(evaluation_from_junit(path)) == bundle
    payload = bundle.model_dump(mode="json")
    payload["registry"]["remaining_blockers"] = []
    with pytest.raises(ValidationError):
        M6PaperFeedScopeArtifactSet.model_validate(payload)
    path.write_text(
        xml.replace("</testsuite>", "<testcase><failure/></testcase></testsuite>")
    )
    with pytest.raises(ValueError):
        evaluation_from_junit(path)


def test_malformed_payload_cannot_publish_or_leak() -> None:
    async def run() -> None:
        f = FeedFixture()
        await f.start()
        payload = f.quote().model_dump(mode="json")
        payload["bid"] = "NOT_A_PRICE_TEST_SENTINEL"
        with pytest.raises(PaperFeedError) as caught:
            await f.service.ingest_payload("QUOTE_V1", payload, NOW)
        assert "TEST_SENTINEL" not in str(caught.value)
        assert not await f.service.readiness(NOW)
        records = await f.store.audits(f.session.feed_session_id)
        assert records[-1].fact is None
        assert "TEST_SENTINEL" not in records[-1].model_dump_json()

    asyncio.run(run())
