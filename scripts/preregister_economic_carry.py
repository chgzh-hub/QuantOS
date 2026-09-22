"""Freeze M1-42 protocol and one TESTING version without running research."""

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
from quantos.research.economic_carry_development_artifacts import (
    EconomicCarryDevelopmentProtocolStore,
)
from quantos.research.economic_carry_development_protocol import (
    HYPOTHESIS_5_HASH,
    M1_16_LEDGER_HASH,
    M1_41_READINESS_AMENDMENT_HASH,
    M1_41_SEMANTIC_SPECIFICATION_HASH,
    EconomicCarryDevelopmentProtocol,
)
from quantos.research.economic_carry_semantic_artifacts import (
    EconomicCarrySemanticArtifactStore,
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
    ECONOMIC_CARRY_CODE,
    ECONOMIC_CARRY_VERSION,
    economic_carry_specification,
)

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M1_16_ROOT = RESEARCH_ROOT / "m1-16"
M1_41_ROOT = RESEARCH_ROOT / "m1-41"
M1_42_ROOT = RESEARCH_ROOT / "m1-42"
BASE_COMMIT = "280c41f39868e76040602bfd5cffb156a612d8fc"
RUNTIME_PATH = ROOT / "quantos/strategy/research/economic_carry.py"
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


async def _counts(
    session_factory: Any, models: Sequence[type[Any]]
) -> tuple[int, ...]:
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
        if not path.is_relative_to(M1_42_ROOT)
        and not path.is_relative_to(RESEARCH_ROOT / "backtests")
    }


def _data_metadata() -> tuple[tuple[str, int, int], ...]:
    rows = []
    for path in DATA_ROOT.rglob("*"):
        if path.is_file() and not path.is_relative_to(M1_42_ROOT):
            stat = path.stat()
            rows.append(
                (path.relative_to(DATA_ROOT).as_posix(), stat.st_size, stat.st_mtime_ns)
            )
    return tuple(sorted(rows))


def _snapshot_count() -> int:
    return len(tuple((DATA_ROOT / "snapshots").glob("*/snapshot.json")))


def _authority_gate() -> None:
    semantic_store = EconomicCarrySemanticArtifactStore(M1_41_ROOT)
    semantic = semantic_store.load_specification()
    amendment = semantic_store.load_amendment()
    ledger = ResearchHypothesisArtifactStore(M1_16_ROOT).load()
    if len(ledger.hypotheses) < 5:
        raise RuntimeError("M1-16 Ledger does not contain Hypothesis 5.")
    hypothesis = ledger.hypotheses[4]
    if (
        ledger.ledger_hash != M1_16_LEDGER_HASH
        or hypothesis.mechanism is not ResearchMechanism.ECONOMIC_CARRY
        or hypothesis.hypothesis_hash != HYPOTHESIS_5_HASH
        or hypothesis.status is not HypothesisStatus.PROPOSED
        or ledger.future_sequence[4] is not ResearchMechanism.ECONOMIC_CARRY
        or semantic.specification_hash != M1_41_SEMANTIC_SPECIFICATION_HASH
        or amendment.amendment_hash != M1_41_READINESS_AMENDMENT_HASH
        or amendment.new_readiness_state
        != "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
        or semantic.candidate_values
        or semantic.candidate_values_selected
        or semantic.candidate_values_frozen
        or semantic.formal_runtime_created
        or semantic.lookahead_protection
        != "RUNTIME_BLIND_TO_ALL_DIVIDEND_CORPORATE_ACTION_FACTS"
        or semantic.accounting_dependency != "POST_STRATEGY_ACCOUNTING_ONLY"
    ):
        raise RuntimeError("M1-42 authority gate failed.")


def _code_provenance() -> str:
    paths = (
        ROOT / "quantos/strategy/research/economic_carry.py",
        ROOT / "quantos/strategy/research/economic_carry_specification.py",
        ROOT / "quantos/strategy/research/registry.py",
        ROOT / "quantos/research/economic_carry_development_protocol.py",
        ROOT / "quantos/research/economic_carry_development_artifacts.py",
        ROOT / "scripts/preregister_economic_carry.py",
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
    store = EconomicCarryDevelopmentProtocolStore(M1_42_ROOT)
    if store.path.exists():
        raise RuntimeError("M1-42 protocol already exists; replacement is prohibited.")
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

        strategy = await strategies.get_by_code(ECONOMIC_CARRY_CODE)
        strategy_created = strategy is None
        if strategy is None:
            strategy = await service.create_strategy(
                ECONOMIC_CARRY_CODE,
                "Economic Carry Exit Continuity Research",
                "M1-42 Corporate-Action-blind exit-only continuity runtime.",
            )
        version = await versions.get_by_strategy_and_version(
            strategy.strategy_id, ECONOMIC_CARRY_VERSION
        )
        version_created = version is None
        if version is None:
            version = await service.create_version(
                strategy.strategy_id,
                ECONOMIC_CARRY_VERSION,
                code_source=source,
                git_commit=BASE_COMMIT,
                notes="M1-42 protocol freeze only; not approved for trading.",
            )
            version = await service.save_specification(
                version.strategy_version_id,
                economic_carry_specification(strategy_id=strategy.strategy_id),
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
            or stored_spec.runtime.runtime_id != ECONOMIC_CARRY_CODE
        ):
            raise RuntimeError("Economic Carry governance identity differs.")
        approval_before = await _approval_count(
            resources.session_factory, version.strategy_version_id
        )
        if approval_before != 0:
            raise RuntimeError("Economic Carry approval count is not zero.")

        protocol = EconomicCarryDevelopmentProtocol.create(
            strategy_version_id=version.strategy_version_id,
            strategy_spec_hash=version.spec_hash,
            strategy_code_hash=source_hash,
            strategy_git_commit=BASE_COMMIT,
            code_provenance=_code_provenance(),
        )
        store.write(protocol)
        if store.load() != protocol:
            raise RuntimeError("M1-42 protocol disk reload differs.")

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
        if (
            production_after != production_before
            or research_after != research_before
            or governance_delta != (1, 1, 1, 0, 1)
            or approval_after != approval_before
        ):
            raise RuntimeError("M1-42 side-effect gate failed.")
    finally:
        await resources.engine.dispose()

    if (
        _historical_hashes() != historical_before
        or _data_metadata() != metadata_before
        or _snapshot_count() != snapshots_before
        or _year_2027_metadata_count() != 0
    ):
        raise RuntimeError("M1-42 historical or data-integrity gate failed.")
    final = store.load()
    return {
        "status": "succeeded",
        "protocol_hash": final.protocol_hash,
        "protocol_state": final.protocol_state,
        "strategy_version_id": str(final.strategy_version_id),
        "strategy_version_status": final.strategy_version_status,
        "parameter_hashes": {
            str(item.exit_continuity_grace_bars): item.parameter_hash
            for item in final.candidates
        },
        "candidate_set": [0, 1, 2],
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
