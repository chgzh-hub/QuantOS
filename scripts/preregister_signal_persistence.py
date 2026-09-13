"""Freeze M1-18 protocol and one TESTING version without running research."""

from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from quantos.config import load_settings
from quantos.core.enums import StrategyStatus
from quantos.db import create_database_resources
from quantos.persistence.models import (
    BacktestMetricsORM,
    BacktestRunORM,
    PortfolioSnapshotORM,
    PositionORM,
    StrategyVersionORM,
    TradeORM,
)
from quantos.persistence.repositories import (
    SQLAlchemyStrategyRepository,
    SQLAlchemyStrategySpecificationRepository,
    SQLAlchemyStrategyVersionRepository,
)
from quantos.persistence.uow import SQLAlchemyStrategyGovernanceUnitOfWork
from quantos.research.hypothesis_development_artifacts import (
    HypothesisDevelopmentProtocolStore,
)
from quantos.research.hypothesis_development_protocol import (
    DEVELOPMENT_SNAPSHOT_HASH,
    M1_16_LEDGER_HASH,
    M1_17_FOUNDATION_HASH,
    SIGNAL_PERSISTENCE_HYPOTHESIS_HASH,
    VALIDATION_SNAPSHOT_HASH,
    HypothesisDevelopmentProtocol,
)
from quantos.research.post_holdout_hypotheses_artifacts import (
    ResearchHypothesisArtifactStore,
)
from quantos.services import StrategyVersionService
from quantos.strategy.research import (
    PERSISTENT_TREND_FILTER_CODE,
    persistent_trend_filter_specification,
)

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
M1_16_ROOT = DATA_ROOT / "research" / "m1-16"
M1_17_ROOT = DATA_ROOT / "research" / "m1-17"
M1_18_ROOT = DATA_ROOT / "research" / "m1-18"
RUNTIME_PATH = ROOT / "quantos/strategy/research/signal_persistence.py"
M1_18_BASE_COMMIT = "a49c23c93bcf975cf1f0e6ca8263f689416cfdcb"
PRODUCTION_MODELS = (TradeORM, PositionORM, PortfolioSnapshotORM)
RESEARCH_MODELS = (BacktestRunORM, BacktestMetricsORM)


async def _count(
    factory: async_sessionmaker[AsyncSession],
    model: type[Any],
) -> int:
    async with factory() as session:
        return int((await session.scalar(select(func.count()).select_from(model))) or 0)


def _metadata_preflight() -> tuple[int, str]:
    ledger = ResearchHypothesisArtifactStore(M1_16_ROOT).load()
    if ledger.ledger_hash != M1_16_LEDGER_HASH:
        raise RuntimeError("M1-16 ledger identity changed.")
    hypothesis = next(
        (
            item
            for item in ledger.hypotheses
            if item.hypothesis_hash == SIGNAL_PERSISTENCE_HYPOTHESIS_HASH
        ),
        None,
    )
    if hypothesis is None:
        raise RuntimeError("Signal Persistence hypothesis identity is absent.")
    binding = json.loads((M1_17_ROOT / "binding.json").read_text())
    expected = {
        "binding_hash": M1_17_FOUNDATION_HASH,
        "ledger_hash": M1_16_LEDGER_HASH,
        "development_snapshot_hash": DEVELOPMENT_SNAPSHOT_HASH,
        "validation_snapshot_hash": VALIDATION_SNAPSHOT_HASH,
    }
    if any(binding.get(key) != value for key, value in expected.items()):
        raise RuntimeError("M1-17 Foundation Binding identity changed.")
    manifest = json.loads((DATA_ROOT / "manifest.json").read_text())
    files = manifest.get("files")
    if not isinstance(files, list):
        raise RuntimeError("Local metadata manifest is malformed.")
    count_2027 = sum(
        1
        for item in files
        if isinstance(item, dict) and item.get("partition_year") == 2027
    )
    if count_2027:
        raise RuntimeError("2027 local price metadata exists; fail closed.")
    return count_2027, hypothesis.hypothesis_hash


async def preregister() -> dict[str, object]:
    count_2027, hypothesis_hash = _metadata_preflight()
    source = RUNTIME_PATH.read_bytes()
    source_hash = hashlib.sha256(source).hexdigest()
    git_commit = M1_18_BASE_COMMIT
    protocol = HypothesisDevelopmentProtocol.create(
        code_provenance=f"git:{git_commit};runtime_sha256:{source_hash}"
    )
    settings = load_settings()
    resources = create_database_resources(settings)
    try:
        before_versions = await _count(resources.session_factory, StrategyVersionORM)
        before_runs = tuple(
            [
                await _count(resources.session_factory, model)
                for model in RESEARCH_MODELS
            ]
        )
        before_production = tuple(
            [
                await _count(resources.session_factory, model)
                for model in PRODUCTION_MODELS
            ]
        )
        before_snapshots = len(tuple((DATA_ROOT / "snapshots").glob("*/snapshot.json")))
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
        strategy = await strategies.get_by_code(PERSISTENT_TREND_FILTER_CODE)
        if strategy is None:
            strategy = await service.create_strategy(
                PERSISTENT_TREND_FILTER_CODE,
                "Signal Persistence Target Percent Research",
                "M1-18 research-only parameterized persistence runtime.",
            )
        version = await versions.get_by_strategy_and_version(
            strategy.strategy_id, "1.0.0"
        )
        created = version is None
        if version is None:
            version = await service.create_version(
                strategy.strategy_id,
                "1.0.0",
                code_source=source,
                git_commit=git_commit,
                notes="M1-18 Signal Persistence Development; not approved for trading.",
            )
            version = await service.save_specification(
                version.strategy_version_id,
                persistent_trend_filter_specification(strategy_id=strategy.strategy_id),
            )
            version = await service.transition(
                version.strategy_version_id, StrategyStatus.TESTING
            )
        if version.status is not StrategyStatus.TESTING:
            raise RuntimeError(
                "Signal Persistence StrategyVersion must remain TESTING."
            )
        if version.code_hash != source_hash:
            raise RuntimeError("Signal Persistence code provenance differs.")
        stored_spec = await specifications.get_by_strategy_version(
            version.strategy_version_id
        )
        if stored_spec is None or version.spec_hash is None:
            raise RuntimeError(
                "Signal Persistence specification provenance is incomplete."
            )
        HypothesisDevelopmentProtocolStore(M1_18_ROOT).write(protocol)
        if HypothesisDevelopmentProtocolStore(M1_18_ROOT).load() != protocol:
            raise RuntimeError("Protocol disk reload differs.")
        after_versions = await _count(resources.session_factory, StrategyVersionORM)
        after_runs = tuple(
            [
                await _count(resources.session_factory, model)
                for model in RESEARCH_MODELS
            ]
        )
        after_production = tuple(
            [
                await _count(resources.session_factory, model)
                for model in PRODUCTION_MODELS
            ]
        )
        after_snapshots = len(tuple((DATA_ROOT / "snapshots").glob("*/snapshot.json")))
        if before_runs != after_runs or before_production != after_production:
            raise RuntimeError("M1-18 created prohibited execution facts.")
        if before_snapshots != after_snapshots:
            raise RuntimeError("M1-18 created a prohibited Snapshot.")
        expected_delta = 1 if created else 0
        if after_versions - before_versions != expected_delta:
            raise RuntimeError("StrategyVersion governance delta is unexpected.")
        return {
            "status": "succeeded",
            "hypothesis_hash": hypothesis_hash,
            "protocol_id": str(protocol.protocol_id),
            "protocol_hash": protocol.protocol_hash,
            "parameter_hashes": {
                str(item.confirmation_bars): item.parameter_hash
                for item in protocol.candidates
            },
            "strategy_version_id": str(version.strategy_version_id),
            "strategy_version_status": version.status.value,
            "strategy_spec_hash": version.spec_hash,
            "strategy_code_hash": version.code_hash,
            "strategy_version_created": created,
            "provider_calls": 0,
            "real_strategy_invocations": 0,
            "benchmark_invocations": 0,
            "backtest_delta": tuple(a - b for b, a in zip(before_runs, after_runs)),
            "production_delta": tuple(
                a - b for b, a in zip(before_production, after_production)
            ),
            "snapshot_delta": after_snapshots - before_snapshots,
            "strategy_version_delta": after_versions - before_versions,
            "metadata_2027_count": count_2027,
        }
    finally:
        await resources.engine.dispose()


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
