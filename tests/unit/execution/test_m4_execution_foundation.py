"""Unit tests for deterministic M4-01 execution contracts."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from pathlib import Path
from typing import cast

import pytest
from pydantic import ValidationError

from quantos.execution.artifacts import (
    M4ExecutionArtifactError,
    M4ExecutionArtifactStore,
    create_m4_execution_artifacts,
)
from quantos.execution.engine import ExecutionEngine
from quantos.execution.interfaces import (
    DisabledOrderFactory,
    ExecutionStartBundleRepository,
)
from quantos.execution.models import (
    ExecutionAttempt,
    ExecutionAuditRecord,
    ExecutionFailureCode,
    ExecutionPolicy,
    ExecutionRequest,
    ExecutionStartBundle,
    ExecutionStartResult,
    ExecutionStartStatus,
)
from quantos.recovery.models import RecoveryReadiness
from quantos.risk.authorization import RecoveredRiskAuthorizationBundle
from quantos.risk.authorization_synthetic import synthetic_authorization_bundle
from quantos.risk.execution_handoff import (
    ExecutionAuthorizationEnvelope,
    ExecutionEnvironment,
)
from quantos.risk.limit_synthetic import SYNTHETIC_LIMIT_NOW


def _readiness(*, redis_available: bool = True) -> RecoveryReadiness:
    return RecoveryReadiness.create(
        postgres_available=True,
        redis_available=redis_available,
        portfolio_recovered=True,
        risk_ledger_recovered=True,
        reconciliation_consistent=True,
        evaluated_at=SYNTHETIC_LIMIT_NOW,
    )


def _recovered(fixture: str = "pass") -> RecoveredRiskAuthorizationBundle:
    bundle = synthetic_authorization_bundle(fixture)  # type: ignore[arg-type]
    from quantos.risk.authorization import derive_authorization_state

    return RecoveredRiskAuthorizationBundle(
        bundle=bundle,
        events=(),
        state=derive_authorization_state(
            bundle.authorization, (), current_time=SYNTHETIC_LIMIT_NOW
        ),
    )


def _envelope(
    recovered: RecoveredRiskAuthorizationBundle,
) -> ExecutionAuthorizationEnvelope:
    return ExecutionAuthorizationEnvelope.create(
        recovered=recovered,
        current_authority=recovered.bundle.authorization.authority_identity,
        recovery_readiness=_readiness(),
        current_time=SYNTHETIC_LIMIT_NOW,
    )


def _policy(
    environment: ExecutionEnvironment = ExecutionEnvironment.SIMULATION,
) -> ExecutionPolicy:
    return ExecutionPolicy.create_testing(
        version="1.0.0",
        environment=environment,
        created_at=SYNTHETIC_LIMIT_NOW,
    )


def _request(fixture: str = "pass") -> ExecutionRequest:
    recovered = _recovered(fixture)
    return ExecutionRequest.create(
        envelope=_envelope(recovered),
        policy=_policy(),
        correlation_id=recovered.bundle.authorization.correlation_id,
        request_timestamp=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1),
    )


class _NeverCalledRepository:
    async def start(self, **kwargs: object) -> ExecutionStartBundle:
        raise AssertionError("disabled execution must not reach persistence")

    async def get_by_attempt_id(self, attempt_id: object) -> None:
        return None

    async def get_by_execution_request_id(self, execution_request_id: object) -> None:
        return None

    async def get_by_authorization_id(self, authorization_id: object) -> None:
        return None

    async def list_by_correlation_id(self, correlation_id: object) -> tuple[()]:
        return ()


def test_execution_request_attempt_audit_and_result_are_deterministic() -> None:
    request = _request()
    assert request == _request()
    attempt = ExecutionAttempt.create(
        request=request, created_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1)
    )
    audit = ExecutionAuditRecord.create(
        request=request,
        attempt=attempt,
        timestamp=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1),
    )
    result = ExecutionStartResult.create(
        status=ExecutionStartStatus.STARTED,
        request=request,
        attempt_id=attempt.execution_attempt_id,
        reason="EXECUTION_ATTEMPT_STARTED",
        idempotent_replay=False,
    )
    assert ExecutionAttempt.create(
        request=request, created_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1)
    ) == attempt
    assert ExecutionStartBundle(attempt=attempt, audit=audit, result=result)


def test_modified_authorization_request_uses_only_effective_intent() -> None:
    recovered = _recovered("modify")
    request = ExecutionRequest.create(
        envelope=_envelope(recovered),
        policy=_policy(),
        correlation_id=recovered.bundle.authorization.correlation_id,
        request_timestamp=SYNTHETIC_LIMIT_NOW,
    )
    authorization = recovered.bundle.authorization
    assert request.effective_intent == authorization.effective_intent
    assert request.effective_intent_hash == authorization.effective_intent_hash
    assert request.effective_intent_hash != authorization.original_intent_hash


def test_request_and_attempt_tampering_fail_validation() -> None:
    request = _request()
    payload = request.model_dump(mode="json")
    payload["effective_intent_hash"] = "f" * 64
    with pytest.raises(ValidationError):
        ExecutionRequest.model_validate(payload)
    attempt = ExecutionAttempt.create(
        request=request, created_at=SYNTHETIC_LIMIT_NOW
    )
    attempt_payload = attempt.model_dump(mode="json")
    attempt_payload["attempt_hash"] = "f" * 64
    with pytest.raises(ValidationError):
        ExecutionAttempt.model_validate(attempt_payload)


@pytest.mark.parametrize(
    "environment",
    [ExecutionEnvironment.PAPER, ExecutionEnvironment.LIVE],
)
def test_paper_and_live_policy_are_not_authorized(
    environment: ExecutionEnvironment,
) -> None:
    with pytest.raises(ValueError, match="not authorized"):
        _policy(environment)


def test_disabled_environment_blocks_without_calling_repository() -> None:
    async def scenario() -> None:
        recovered = _recovered()
        envelope = _envelope(recovered)
        policy = _policy(ExecutionEnvironment.DISABLED)
        engine = ExecutionEngine(
            cast(ExecutionStartBundleRepository, _NeverCalledRepository())
        )
        result = await engine.start(
            envelope=envelope,
            policy=policy,
            correlation_id=recovered.bundle.authorization.correlation_id,
            current_authority=recovered.bundle.authorization.authority_identity,
            recovery_readiness=_readiness(),
            current_time=SYNTHETIC_LIMIT_NOW,
        )
        assert isinstance(result, ExecutionStartResult)
        assert result.status is ExecutionStartStatus.BLOCKED
        assert (
            result.machine_safe_reason
            == ExecutionFailureCode.ENVIRONMENT_DISABLED.value
        )

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("ledger", "redis", "code"),
    [
        (False, True, ExecutionFailureCode.AUTHORIZATION_LEDGER_UNAVAILABLE),
        (True, False, ExecutionFailureCode.RECOVERY_NOT_READY),
    ],
)
def test_ledger_outage_and_degraded_recovery_block_before_repository(
    ledger: bool, redis: bool, code: ExecutionFailureCode
) -> None:
    async def scenario() -> None:
        recovered = _recovered()
        engine = ExecutionEngine(
            cast(ExecutionStartBundleRepository, _NeverCalledRepository())
        )
        result = await engine.start(
            envelope=_envelope(recovered),
            policy=_policy(),
            correlation_id=recovered.bundle.authorization.correlation_id,
            current_authority=recovered.bundle.authorization.authority_identity,
            recovery_readiness=_readiness(redis_available=redis),
            current_time=SYNTHETIC_LIMIT_NOW,
            durable_ledger_available=ledger,
        )
        assert isinstance(result, ExecutionStartResult)
        assert result.machine_safe_reason == code.value

    asyncio.run(scenario())


def test_order_factory_is_disabled_and_no_broker_implementation_exists() -> None:
    with pytest.raises(RuntimeError, match="ORDER_FACTORY_NOT_ENABLED"):
        DisabledOrderFactory().create_order(request=_request(), policy=_policy())


def test_domain_models_are_frozen() -> None:
    request = _request()
    with pytest.raises(ValidationError):
        request.execution_request_hash = "f" * 64


def test_no_artifact_path_is_touched_by_domain_model_creation(tmp_path: Path) -> None:
    _request()
    assert list(tmp_path.iterdir()) == []


def test_four_governance_artifacts_are_deterministic_and_complete() -> None:
    first = create_m4_execution_artifacts()
    assert first == create_m4_execution_artifacts()
    architecture, evaluation, decision, traceability = first
    assert architecture.state == "M4_EXECUTION_FOUNDATION_READY"
    assert architecture.default_environment == "DISABLED"
    assert len(evaluation.scenario_results) == 25
    assert evaluation.all_scenarios_passed
    assert set(decision.failure_taxonomy) == {
        item.value for item in ExecutionFailureCode
    }
    assert (
        traceability.execution_request_identity_status
        == "RESOLVED_AT_EXECUTION_FOUNDATION"
    )
    assert not traceability.downstream_trace_complete


def test_artifact_store_reload_idempotency_and_tamper(tmp_path: Path) -> None:
    values = create_m4_execution_artifacts()
    store = M4ExecutionArtifactStore(tmp_path)
    paths = store.write_all(values)
    assert store.write_all(values) == paths
    assert store.load_all() == values
    paths[0].write_text("{}", encoding="utf-8")
    with pytest.raises(M4ExecutionArtifactError):
        store.load_all()
