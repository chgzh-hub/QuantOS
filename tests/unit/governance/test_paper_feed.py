"""Actual M6-02 scenario evidence. Every registered case performs assertions."""

import ast
import asyncio
import socket
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from quantos.execution.paper_feed_models import (
    AllowlistStatus,
    FeedConnectionState,
    FeedInstrument,
    PaperFeedError,
    PaperInstrumentAllowlist,
    PaperInstrumentScopeValidator,
    PaperMarketDataProviderIdentity,
)
from quantos.execution.paper_feed_provider import OperationalPaperMarketDataProvider
from quantos.governance.paper_feed_scope import (
    BLOCKERS,
    SCENARIOS,
    M6PaperOperationalFeedArchitecture,
    PaperActivationDryRunV3,
    PaperActivationPreflightV3,
    evaluation_from_junit,
)
from tests.unit.governance.paper_feed_fixtures import (
    INSTRUMENT,
    NOW,
    FeedFixture,
    MemoryFeedStore,
)


def scope_check(f: FeedFixture, **changes: Any) -> None:
    values: dict[str, Any] = dict(
        scope=f.scope,
        provider=f.identity,
        binding=f.binding,
        policy=f.policy,
        now=NOW,
        instrument=INSTRUMENT,
        execution_policy_hash=f.scope.policy_hash,
        model_hash=f.scope.model_hash,
        market_authority_hash=f.authority.authority_hash,
    )
    values.update(changes)
    PaperInstrumentScopeValidator.validate(**values)


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_feed_scenario(
    scenario: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls: list[str] = []

    def forbidden(*args: object, **kwargs: object) -> None:
        calls.append("external")
        raise AssertionError("M6-02 forbidden external call")

    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    asyncio.run(run_scenario(scenario, tmp_path))
    assert calls == []


async def run_scenario(s: str, tmp_path: Path) -> None:
    f = FeedFixture()
    if s == "protocol":
        assert isinstance(f.provider, OperationalPaperMarketDataProvider)
        assert await f.provider.get_latest_quote(INSTRUMENT) is None
        assert await f.provider.get_latest_bar(INSTRUMENT) is None
    elif s in {"identity", "capability", "capability_supported"}:
        assert f.identity.environment == "TEST_ONLY"
        assert f.identity.source_class == "OPERATIONAL_PAPER_FEED"
        assert INSTRUMENT in f.provider.capabilities.supported_instruments
        assert len(f.identity.capability_hash) == 64
        assert f.identity == PaperMarketDataProviderIdentity.model_validate_json(
            f.identity.model_dump_json()
        )
    elif s in {
        "quote_crossed",
        "quote_zero_bid",
        "quote_zero_ask",
        "bar_ohlc",
        "bar_volume",
        "float_rejected",
        "naive_rejected",
    }:
        with pytest.raises(ValidationError):
            if s == "quote_crossed":
                f.quote(bid="102")
            elif s == "quote_zero_bid":
                f.quote(bid="0")
            elif s == "quote_zero_ask":
                f.quote(ask="0")
            elif s == "bar_ohlc":
                f.bar(high="99")
            elif s == "bar_volume":
                f.bar(volume="-1")
            elif s == "float_rejected":
                f.quote(bid=100.0)
            else:
                f.quote(timestamp=NOW.replace(tzinfo=None))
    elif s in {
        "scope_missing",
        "scope_draft",
        "scope_revoked",
        "scope_unknown",
        "scope_exchange",
        "gtc_blocked",
        "scope_policy",
        "scope_model",
        "scope_venue",
        "scope_expired",
        "scope_future",
        "capability_unsupported",
    }:
        changes: dict[str, Any] = {}
        if s == "scope_missing":
            changes["scope"] = None
        elif s in {"scope_draft", "scope_revoked"}:
            changes["scope"] = PaperInstrumentAllowlist.model_validate(
                {
                    **f.scope.model_dump(exclude={"content_hash"}),
                    "status": AllowlistStatus.DRAFT
                    if s == "scope_draft"
                    else AllowlistStatus.REVOKED,
                }
            )
        elif s in {"scope_unknown", "scope_exchange"}:
            changes["instrument"] = FeedInstrument(
                instrument_id=uuid4()
                if s == "scope_unknown"
                else INSTRUMENT.instrument_id,
                symbol=INSTRUMENT.symbol,
                exchange="OTHER" if s == "scope_exchange" else INSTRUMENT.exchange,
            )
        elif s == "gtc_blocked":
            changes["tif"] = "GTC"
        elif s == "scope_policy":
            changes["execution_policy_hash"] = "5" * 64
        elif s == "scope_model":
            changes["model_hash"] = "5" * 64
        elif s == "scope_venue":
            changes["venue"] = "EXTERNAL"
        elif s == "scope_future":
            changes["now"] = NOW - timedelta(seconds=1)
        elif s == "scope_expired":
            scope = PaperInstrumentAllowlist.model_validate(
                {
                    **f.scope.model_dump(exclude={"content_hash"}),
                    "expires_at": NOW + timedelta(seconds=1),
                }
            )
            changes.update(
                scope=scope,
                now=NOW + timedelta(seconds=2),
                binding=f.binding.model_copy(
                    update={"allowlist_hash": scope.content_hash}
                ),
            )
        else:
            provider = PaperMarketDataProviderIdentity.model_validate(
                {
                    **f.identity.model_dump(exclude={"content_hash"}),
                    "supported_instruments": (),
                }
            )
            changes.update(
                provider=provider,
                binding=f.binding.model_copy(
                    update={"provider_hash": provider.content_hash}
                ),
            )
        with pytest.raises(PaperFeedError):
            scope_check(f, **changes)
    elif s in {"scope_allowed", "market_allowed", "limit_allowed", "day_allowed"}:
        scope_check(f, order_type="LIMIT" if s == "limit_allowed" else "MARKET")
    elif s == "hash_tamper":
        with pytest.raises(ValidationError):
            PaperInstrumentAllowlist.model_validate(
                {**f.scope.model_dump(), "version": "tampered"}
            )
    elif s in {"not_configured", "connect_failure"}:
        await f.store.save_allowlist(f.scope)
        await f.store.create_session(f.session)
        if s == "not_configured":
            f.service.provider = None
        else:
            f.provider.fail_connect = True
        with pytest.raises(PaperFeedError):
            await f.service.connect(NOW)
        assert not await f.service.readiness(NOW)
    elif s in {
        "feed_blocker",
        "scope_blocker",
        "both_blockers",
        "activation_denied",
        "human_absent",
        "activation_authority_absent",
        "paper_disabled",
        "live_disabled",
    }:
        result = await PaperActivationPreflightV3.evaluate(
            service=None, now=NOW, database_ready=True, migrations_ready=True
        )
        assert set(BLOCKERS) <= set(result.blocker_codes)
        dry = PaperActivationDryRunV3(preflight=result)
        assert (
            not dry.actual_activation_allowed
            and not result.paper_enabled
            and not result.live_enabled
        )
    elif s in {"zero_provider", "zero_broker", "zero_research", "zero_2027"}:
        # Dependency guard plus socket prohibition; no market-data reads.
        source = Path("quantos/execution/paper_feed_service.py").read_text()
        imports = [
            n.module or ""
            for n in ast.walk(ast.parse(source))
            if isinstance(n, ast.ImportFrom)
        ]
        assert not any(
            any(
                word in name
                for word in (
                    "backtest",
                    "research",
                    "adapters",
                    "broker_fill",
                    "accounting",
                )
            )
            for name in imports
        )
        assert "2027" not in source and "read_parquet" not in source
        assert not list(tmp_path.iterdir())
        result = await PaperActivationPreflightV3.evaluate(
            service=None, now=NOW, database_ready=True, migrations_ready=True
        )
        assert not result.real_provider_configured
    else:
        await f.start()
        if s == "connect":
            assert f.service.session.connection_state == FeedConnectionState.CONNECTED
            assert not await f.service.readiness(NOW)
        elif s == "disconnect":
            await f.service.disconnect(NOW)
            assert not await f.service.health()
            assert f.provider.subscriptions == ()
        elif s in {
            "quote_valid",
            "bar_valid",
            "healthy",
            "scope_test_only",
            "test_config",
        }:
            fact = f.bar() if s == "bar_valid" else f.quote()
            context = await f.service.ingest(fact, NOW)
            assert context is not None and context.fact.timestamp == NOW
            assert context.binding == f.binding and context.environment == "TEST_ONLY"
            assert await f.service.readiness(NOW)
            result = await PaperActivationPreflightV3.evaluate(
                service=f.service, now=NOW, database_ready=True, migrations_ready=True
            )
            assert result.technical_feed_ready and result.durable_scope_valid
            assert set(BLOCKERS) <= set(result.blocker_codes)
        elif s in {
            "quote_future",
            "quote_stale",
            "bar_timeframe",
            "provider_mismatch",
            "authority_mismatch",
            "schema_mismatch",
            "future_received",
            "late_message",
        }:
            fact = f.quote()
            when = NOW
            if s in {"quote_future", "future_received"}:
                fact = f.quote(
                    timestamp=NOW + timedelta(seconds=1)
                    if s == "quote_future"
                    else NOW,
                    received_at=NOW + timedelta(seconds=1),
                )
            elif s in {"quote_stale", "late_message"}:
                when = NOW + timedelta(seconds=11)
            elif s == "bar_timeframe":
                fact = f.bar(timeframe="1d")
            elif s == "provider_mismatch":
                fact = f.quote(provider_hash="5" * 64)
            elif s == "authority_mismatch":
                fact = f.quote(authority_hash="5" * 64)
            else:
                with pytest.raises(PaperFeedError, match="SCHEMA_INVALID"):
                    await f.service.ingest_payload("UNKNOWN", {}, NOW)
                assert not await f.service.readiness(NOW)
                return
            with pytest.raises(PaperFeedError):
                await f.service.ingest(fact, when)
            assert not await f.service.readiness(when)
        elif s == "audit_failure":
            assert isinstance(f.store, MemoryFeedStore)
            count = len(f.store.records)
            f.store.fail_append = True
            with pytest.raises(PaperFeedError, match="AUDIT_FAILURE"):
                await f.service.ingest(f.quote(), NOW)
            assert len(f.store.records) == count
            assert not await f.service.health()
        else:
            await f.service.ingest(f.quote(), NOW)
            if s == "quote_duplicate":
                count = len(await f.store.audits(f.session.feed_session_id))
                assert (
                    await f.service.ingest(
                        f.quote(received_at=NOW + timedelta(seconds=1)),
                        NOW + timedelta(seconds=1),
                    )
                    is None
                )
                assert len(await f.store.audits(f.session.feed_session_id)) == count
            elif s in {"message_conflict", "quote_out_of_order", "sequence_gap"}:
                changes = (
                    {"ask": "102"}
                    if s == "message_conflict"
                    else {
                        "message_id": "TEST_ONLY_2",
                        "sequence": 0 if s == "quote_out_of_order" else 3,
                    }
                )
                with pytest.raises(PaperFeedError):
                    await f.service.ingest(f.quote(**changes), NOW)
                assert not await f.service.readiness(NOW)
            elif s in {"degraded", "blocked"}:
                if s == "blocked":
                    f.provider.connected = False
                with pytest.raises(PaperFeedError):
                    await f.service.context_for_matching(
                        INSTRUMENT, "QUOTE_V1", NOW + timedelta(seconds=11)
                    )
                assert not await f.service.readiness(NOW + timedelta(seconds=11))
            elif s == "restart":
                restarted = f.new_service(f.service.session)
                plan = await restarted.recover()
                assert plan.last_valid_fact == f.quote() and plan.execution_blocked
                assert not await restarted.health() and not await restarted.readiness(
                    NOW
                )
            elif s in {
                "reconnect",
                "reconnect_stale",
                "reconnect_failure",
                "duplicate_after_reconnect",
            }:
                await f.service.disconnect(NOW)
                f.provider.fail_connect = s == "reconnect_failure"
                if f.provider.fail_connect:
                    with pytest.raises(PaperFeedError, match="CONNECTION_FAILED"):
                        await f.service.connect(NOW, reconnect=True)
                else:
                    await f.service.connect(NOW, reconnect=True)
                    assert not await f.service.readiness(NOW)
                    if s == "reconnect":
                        await f.service.ingest(
                            f.quote(message_id="TEST_ONLY_2", sequence=2), NOW
                        )
                        assert await f.service.readiness(NOW)
                    elif s == "reconnect_stale":
                        with pytest.raises(PaperFeedError, match="STALE"):
                            await f.service.ingest(
                                f.quote(message_id="TEST_ONLY_2", sequence=2),
                                NOW + timedelta(seconds=11),
                            )
                    else:
                        assert await f.service.ingest(f.quote(), NOW) is None
                        assert not await f.service.readiness(NOW)
            else:
                pytest.fail(f"Unimplemented scenario: {s}")


def test_artifact_tamper_and_missing_evidence(tmp_path: Path) -> None:
    artifact = M6PaperOperationalFeedArchitecture()
    path = tmp_path / "architecture.json"
    path.write_text(artifact.model_dump_json())
    assert (
        M6PaperOperationalFeedArchitecture.model_validate_json(path.read_text())
        == artifact
    )
    with pytest.raises(ValidationError):
        M6PaperOperationalFeedArchitecture.model_validate(
            {**artifact.model_dump(), "components": ()}
        )
    evidence = tmp_path / "empty.xml"
    evidence.write_text("<testsuites/>")
    with pytest.raises(ValueError):
        evaluation_from_junit(evidence)
