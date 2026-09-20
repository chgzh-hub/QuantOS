"""Freeze M1-31 protocol and one TESTING version without running research."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from quantos.config import load_settings
from quantos.core.enums import StrategyStatus
from quantos.db import create_database_resources
from quantos.persistence.models import (
    AuditRecordORM,
    BacktestArtifactORM,
    BacktestMetricsORM,
    BacktestRunORM,
    OrderIntentORM,
    OrderORM,
    PortfolioSnapshotORM,
    PositionORM,
    RiskDecisionORM,
    SignalORM,
    StrategyApprovalRecordORM,
    StrategyORM,
    StrategySpecificationORM,
    StrategyVersionORM,
    TradeORM,
)
from quantos.persistence.repositories import (
    SQLAlchemyStrategyRepository,
    SQLAlchemyStrategySpecificationRepository,
    SQLAlchemyStrategyVersionRepository,
)
from quantos.persistence.uow import SQLAlchemyStrategyGovernanceUnitOfWork
from quantos.research.exposure_control_development_artifacts import (
    ExposureControlDevelopmentProtocolStore,
)
from quantos.research.exposure_control_development_protocol import (
    HYPOTHESIS_3_HASH,
    M1_16_LEDGER_HASH,
    M1_29_READINESS_HASH,
    M1_30_READINESS_AMENDMENT_HASH,
    M1_30_SEMANTIC_SPECIFICATION_HASH,
    ExposureControlDevelopmentProtocol,
)
from quantos.research.exposure_control_readiness_artifacts import (
    ExposureControlClosureReadinessStore,
)
from quantos.research.exposure_control_semantic_artifacts import (
    ExposureControlSemanticArtifactStore,
)
from quantos.research.post_holdout_hypotheses_artifacts import (
    ResearchHypothesisArtifactStore,
)
from quantos.research.post_holdout_hypotheses_models import (
    HypothesisStatus,
    ResearchMechanism,
)
from quantos.services import StrategyVersionService
from quantos.strategy.research import (
    EXPOSURE_CONTROL_CODE,
    EXPOSURE_CONTROL_VERSION,
    exposure_control_specification,
)

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M1_16_ROOT = RESEARCH_ROOT / "m1-16"
M1_29_ROOT = RESEARCH_ROOT / "m1-29"
M1_30_ROOT = RESEARCH_ROOT / "m1-30"
M1_31_ROOT = RESEARCH_ROOT / "m1-31"
BASE_COMMIT = "4e7b67afd8178a87f1f8153702fe6e2d3aeb7f09"
RUNTIME_PATH = ROOT / "quantos/strategy/research/exposure_control.py"
PRODUCTION_MODELS = (
    SignalORM,
    OrderIntentORM,
    RiskDecisionORM,
    OrderORM,
    TradeORM,
    PositionORM,
    PortfolioSnapshotORM,
)
RESEARCH_MODELS = (BacktestRunORM, BacktestMetricsORM, BacktestArtifactORM)
GOVERNANCE_MODELS = (
    StrategyORM,
    StrategyVersionORM,
    StrategySpecificationORM,
    StrategyApprovalRecordORM,
    AuditRecordORM,
)


async def _counts(session_factory: Any, models: Sequence[type[Any]]) -> tuple[int, ...]:
    async with session_factory() as session:
        values: list[int] = []
        for model in models:
            count = await session.scalar(select(func.count()).select_from(model))
            values.append(int(count or 0))
        return tuple(values)


async def _approval_count(session_factory: Any, version_id: object) -> int:
    async with session_factory() as session:
        count = await session.scalar(
            select(func.count())
            .select_from(StrategyApprovalRecordORM)
            .where(StrategyApprovalRecordORM.strategy_version_id == version_id)
        )
        return int(count or 0)


def _year_2027_metadata_count() -> int:
    manifest = json.loads((DATA_ROOT / "manifest.json").read_text())
    files = manifest.get("files")
    if not isinstance(files, list):
        raise RuntimeError("Local metadata manifest is malformed.")
    return sum(
        1
        for item in files
        if isinstance(item, dict) and item.get("partition_year") == 2027
    )


def _historical_hashes() -> dict[str, str]:
    return {
        path.relative_to(RESEARCH_ROOT).as_posix(): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in RESEARCH_ROOT.rglob("*.json")
        if not path.is_relative_to(M1_31_ROOT)
        and not path.is_relative_to(RESEARCH_ROOT / "backtests")
    }


def _data_metadata() -> tuple[tuple[str, int, int], ...]:
    rows = []
    for path in DATA_ROOT.rglob("*"):
        if path.is_file() and not path.is_relative_to(M1_31_ROOT):
            stat = path.stat()
            rows.append(
                (path.relative_to(DATA_ROOT).as_posix(), stat.st_size, stat.st_mtime_ns)
            )
    return tuple(sorted(rows))


def _snapshot_count() -> int:
    return len(tuple((DATA_ROOT / "snapshots").glob("*/snapshot.json")))


def _authority_gate() -> None:
    m1_29 = ExposureControlClosureReadinessStore(M1_29_ROOT).load_readiness()
    m1_30_store = ExposureControlSemanticArtifactStore(M1_30_ROOT)
    specification = m1_30_store.load_specification()
    amendment = m1_30_store.load_amendment()
    ledger = ResearchHypothesisArtifactStore(M1_16_ROOT).load()
    hypothesis = ledger.hypotheses[2]
    if (
        ledger.ledger_hash != M1_16_LEDGER_HASH
        or hypothesis.mechanism is not ResearchMechanism.EXPOSURE_CONTROL
        or hypothesis.hypothesis_hash != HYPOTHESIS_3_HASH
        or hypothesis.status is not HypothesisStatus.PROPOSED
        or m1_29.readiness_hash != M1_29_READINESS_HASH
        or m1_29.readiness_state != "NOT_READY"
        or specification.specification_hash != M1_30_SEMANTIC_SPECIFICATION_HASH
        or amendment.amendment_hash != M1_30_READINESS_AMENDMENT_HASH
        or amendment.new_readiness_state != "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
    ):
        raise RuntimeError("M1-31 authority gate failed.")


def _code_provenance() -> str:
    paths = (
        ROOT / "quantos/strategy/research/exposure_control.py",
        ROOT / "quantos/strategy/research/exposure_control_specification.py",
        ROOT / "quantos/research/exposure_control_development_protocol.py",
        ROOT / "quantos/research/exposure_control_development_artifacts.py",
        ROOT / "scripts/preregister_exposure_control.py",
    )
    source_hashes = {
        path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in paths
    }
    return f"base_git:{BASE_COMMIT};sources:" + json.dumps(
        source_hashes, sort_keys=True, separators=(",", ":")
    )


async def preregister() -> dict[str, object]:
    for credential in (
        "QUANTOS_TIINGO_API_TOKEN",
        "QUANTOS_ALPHA_VANTAGE_API_KEY",
    ):
        os.environ.pop(credential, None)
    store = ExposureControlDevelopmentProtocolStore(M1_31_ROOT)
    if store.path.exists():
        raise RuntimeError("M1-31 protocol already exists; replacement is prohibited.")
    _authority_gate()
    if _year_2027_metadata_count() != 0:
        raise RuntimeError("2027 local price metadata exists; fail closed.")
    historical_before = _historical_hashes()
    metadata_before = _data_metadata()
    snapshots_before = _snapshot_count()
    source = RUNTIME_PATH.read_bytes()
    source_hash = hashlib.sha256(source).hexdigest()

    resources = create_database_resources(load_settings())
    try:
        production_before = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_before = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_before = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        strategies = SQLAlchemyStrategyRepository(resources.session_factory)
        versions = SQLAlchemyStrategyVersionRepository(resources.session_factory)
        specifications = SQLAlchemyStrategySpecificationRepository(
            resources.session_factory
        )
        service = StrategyVersionService(
            strategies,
            versions,
            SQLAlchemyStrategyGovernanceUnitOfWork(resources.session_factory),
        )

        strategy = await strategies.get_by_code(EXPOSURE_CONTROL_CODE)
        strategy_created = strategy is None
        if strategy is None:
            strategy = await service.create_strategy(
                EXPOSURE_CONTROL_CODE,
                "Exposure Control Target Percent Research",
                "M1-31 fixed OFF-regime exposure-floor research runtime.",
            )
        version = await versions.get_by_strategy_and_version(
            strategy.strategy_id, EXPOSURE_CONTROL_VERSION
        )
        version_created = version is None
        if version is None:
            version = await service.create_version(
                strategy.strategy_id,
                EXPOSURE_CONTROL_VERSION,
                code_source=source,
                git_commit=BASE_COMMIT,
                notes="M1-31 protocol freeze only; not approved for trading.",
            )
            version = await service.save_specification(
                version.strategy_version_id,
                exposure_control_specification(strategy_id=strategy.strategy_id),
            )
            version = await service.transition(
                version.strategy_version_id, StrategyStatus.TESTING
            )
        stored_spec = await specifications.get_by_strategy_version(
            version.strategy_version_id
        )
        if (
            not strategy_created
            or not version_created
            or version.status is not StrategyStatus.TESTING
            or version.code_hash != source_hash
            or version.git_commit != BASE_COMMIT
            or version.spec_hash is None
            or stored_spec is None
            or stored_spec.runtime is None
            or stored_spec.runtime.runtime_id != EXPOSURE_CONTROL_CODE
        ):
            raise RuntimeError("Exposure Control governance identity differs.")
        approval_before = await _approval_count(
            resources.session_factory, version.strategy_version_id
        )
        if approval_before != 0:
            raise RuntimeError("Exposure Control approval count is not zero.")

        protocol = ExposureControlDevelopmentProtocol.create(
            strategy_version_id=version.strategy_version_id,
            strategy_spec_hash=version.spec_hash,
            strategy_code_hash=source_hash,
            strategy_git_commit=BASE_COMMIT,
            code_provenance=_code_provenance(),
        )
        store.write(protocol)
        if store.load() != protocol:
            raise RuntimeError("M1-31 protocol disk reload differs.")

        production_after = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_after = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_after = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        approval_after = await _approval_count(
            resources.session_factory, version.strategy_version_id
        )
        governance_delta = tuple(
            after - before
            for before, after in zip(governance_before, governance_after, strict=True)
        )
        expected_governance_delta = (1, 1, 1, 0, 1)
        if (
            production_after != production_before
            or research_after != research_before
            or governance_delta != expected_governance_delta
            or approval_after != approval_before
        ):
            raise RuntimeError("M1-31 side-effect gate failed.")
    finally:
        await resources.engine.dispose()

    if (
        _historical_hashes() != historical_before
        or _data_metadata() != metadata_before
        or _snapshot_count() != snapshots_before
        or _year_2027_metadata_count() != 0
    ):
        raise RuntimeError("M1-31 historical or data-integrity gate failed.")
    final = store.load()
    return {
        "status": "succeeded",
        "protocol_hash": final.protocol_hash,
        "strategy_version_id": str(final.strategy_version_id),
        "strategy_version_status": final.strategy_version_status,
        "parameter_hashes": {
            str(item.off_state_target_percent): item.parameter_hash
            for item in final.candidates
        },
        "development_reservation": final.development_reservation,
        "provider_calls": 0,
        "real_development_runs": 0,
        "validation_runs": 0,
        "benchmark_runs": 0,
        "backtest_delta": 0,
        "metrics_delta": 0,
        "snapshot_delta": 0,
        "strategy_version_delta": governance_delta[1],
        "approval_delta": 0,
        "production_delta": 0,
        "year_2027_metadata_count": 0,
    }


def main() -> int:
    try:
        result = asyncio.run(preregister())
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
