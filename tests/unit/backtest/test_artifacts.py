"""Atomic and integrity-checked M0-19 artifact storage tests."""

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pyarrow.parquet as pq  # type: ignore[import-untyped]
import pytest
from pydantic import ValidationError

from quantos.backtest.analytics import PerformanceAnalyzer
from quantos.backtest.artifacts import BacktestArtifactBundle, BacktestArtifactStore
from quantos.backtest.exceptions import (
    BacktestArtifactConflictError,
    BacktestArtifactError,
    BacktestArtifactIntegrityError,
)
from quantos.backtest.models import BacktestRunResult
from quantos.backtest.performance_models import (
    BacktestArtifactMetadata,
    BacktestArtifactType,
    BacktestMetrics,
    EquityCurve,
    EquityPoint,
    PersistedBacktestRun,
)
from quantos.core.enums import BacktestRunStatus

UTC = timezone.utc
RUN_ID = UUID("00000000-0000-0000-0000-000000000019")
START = datetime(2026, 1, 5, 2, tzinfo=UTC)


def curve() -> EquityCurve:
    points = tuple(
        EquityPoint(
            timestamp=START + timedelta(days=index),
            cash=Decimal(value),
            market_value=Decimal("0"),
            equity=Decimal(value),
            realized_pnl=Decimal(value) - Decimal("100"),
            unrealized_pnl=Decimal("0"),
        )
        for index, value in enumerate(("100", "110", "108"))
    )
    return EquityCurve(
        run_id=RUN_ID,
        points=points,
        initial_equity=Decimal("100"),
        final_equity=Decimal("108"),
        start=points[0].timestamp,
        end=points[-1].timestamp,
    )


def persisted_run() -> PersistedBacktestRun:
    return PersistedBacktestRun(
        run_id=RUN_ID,
        strategy_id=uuid4(),
        strategy_version="0.1.0",
        strategy_version_id=uuid4(),
        strategy_spec_hash="1" * 64,
        strategy_code_hash="2" * 64,
        git_commit="3" * 40,
        dataset_snapshot_id=uuid4(),
        dataset_snapshot_hash="4" * 64,
        config_hash="5" * 64,
        input_hash="6" * 64,
        result_hash="7" * 64,
        status=BacktestRunStatus.SUCCEEDED,
        started_at=START,
        finished_at=START + timedelta(days=2),
        processed_bars=3,
        trades_count=0,
    )


def test_input_hash_v2_requires_runtime_provenance() -> None:
    payload = persisted_run().model_dump()
    payload["input_hash_version"] = 2

    with pytest.raises(ValidationError, match="runtime provenance"):
        PersistedBacktestRun.model_validate(payload)


def metrics() -> BacktestMetrics:
    value = curve()
    result = BacktestRunResult(
        run_id=RUN_ID,
        input_hash="6" * 64,
        strategy_version_id=uuid4(),
        dataset_snapshot_id=uuid4(),
        status=BacktestRunStatus.SUCCEEDED,
        started_at=START,
        finished_at=START + timedelta(days=2),
        processed_bars=3,
        emitted_signals=0,
        emitted_order_intents=0,
        risk_passed_intents=0,
        risk_rejected_intents=0,
        orders_created=0,
        orders_filled=0,
        orders_rejected=0,
        orders_cancelled=0,
        trades_count=0,
        ending_cash=Decimal("108"),
        market_value=Decimal("0"),
        ending_equity=Decimal("108"),
        realized_pnl=Decimal("8"),
        unrealized_pnl=Decimal("0"),
        open_positions_count=0,
        result_hash="7" * 64,
    )
    return PerformanceAnalyzer().analyze(
        result=result,
        curve=value,
        realized_pnl_events=(),
        trades=(),
        trading_sessions=(),
        exchanges=("TESTEX", "OTHER"),
    )


def write_bundle(root: Path) -> BacktestArtifactBundle:
    return BacktestArtifactStore(root).write_success(
        run=persisted_run(), metrics=metrics(), curve=curve()
    )


def test_parquet_round_trip_preserves_decimal_utc_metadata_and_hash(
    tmp_path: Path,
) -> None:
    store = BacktestArtifactStore(tmp_path)
    bundle = write_bundle(tmp_path)
    equity_metadata = bundle.metadata[0]
    path = store.validate(equity_metadata)
    loaded = store.load_equity_curve(equity_metadata, initial_equity=Decimal("100"))
    parquet = pq.ParquetFile(path)
    file_metadata = parquet.schema_arrow.metadata or {}

    assert loaded == curve()
    assert parquet.metadata.num_rows == 3
    assert "decimal128(38, 18)" in str(parquet.schema_arrow)
    assert file_metadata[b"quantos_schema"] == b"backtest_equity_curve"
    assert file_metadata[b"schema_version"] == b"1"
    assert file_metadata[b"run_id"] == str(RUN_ID).encode()
    assert file_metadata[b"input_hash"] == b"6" * 64
    assert file_metadata[b"result_hash"] == b"7" * 64


def test_result_json_is_canonical_summary_not_secret_or_source(tmp_path: Path) -> None:
    store = BacktestArtifactStore(tmp_path)
    bundle = write_bundle(tmp_path)
    summary = next(
        item
        for item in bundle.metadata
        if item.artifact_type is BacktestArtifactType.RESULT_SUMMARY
    )
    document = json.loads(store.validate(summary).read_text(encoding="utf-8"))

    assert document["run_id"] == str(RUN_ID)
    assert document["schema_version"] == 3
    assert document["analytics_version"] == 1
    assert document["execution_costs"] == {
        "commission_model": "none",
        "commission_rate": "0",
        "execution_cost_hash": persisted_run().execution_cost_hash,
        "model_version": 1,
        "slippage_bps": "0",
        "slippage_model": "none",
    }
    assert document["execution_cost_summary"] == {
        "total_commission": "0",
        "total_execution_cost": "0",
        "total_slippage_cost": "0",
    }
    assert "strategy_source" not in document
    assert "secret" not in document


@pytest.mark.parametrize("artifact_index", [0, 1])
def test_tampered_artifact_is_rejected(tmp_path: Path, artifact_index: int) -> None:
    store = BacktestArtifactStore(tmp_path)
    bundle = write_bundle(tmp_path)
    metadata = bundle.metadata[artifact_index]
    path = tmp_path / metadata.relative_path
    path.write_bytes(path.read_bytes() + b"tampered")

    with pytest.raises(BacktestArtifactIntegrityError, match="hash mismatch"):
        store.validate(metadata)


def test_existing_run_directory_is_never_overwritten(tmp_path: Path) -> None:
    write_bundle(tmp_path)

    with pytest.raises(BacktestArtifactConflictError, match="already exists"):
        write_bundle(tmp_path)


def test_relative_path_rejects_absolute_and_traversal() -> None:
    values = {
        "run_id": RUN_ID,
        "artifact_type": BacktestArtifactType.EQUITY_CURVE,
        "content_hash": "1" * 64,
        "schema_version": 1,
        "record_count": 1,
    }
    with pytest.raises(ValidationError):
        BacktestArtifactMetadata.model_validate(
            {**values, "relative_path": "/tmp/result"}
        )
    with pytest.raises(ValidationError):
        BacktestArtifactMetadata.model_validate(
            {**values, "relative_path": f"backtests/{RUN_ID}/../other"}
        )


def test_cleanup_removes_only_new_run_directory(tmp_path: Path) -> None:
    unrelated = tmp_path / "backtests" / str(uuid4())
    unrelated.mkdir(parents=True)
    marker = unrelated / "keep"
    marker.write_text("keep", encoding="utf-8")
    store = BacktestArtifactStore(tmp_path)
    bundle = write_bundle(tmp_path)

    store.cleanup_new_bundle(bundle)

    assert not bundle.run_directory.exists()
    assert marker.exists()


def test_symlinked_artifact_root_cannot_escape_data_root(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    outside = tmp_path / "outside"
    data_root.mkdir()
    outside.mkdir()
    (data_root / "backtests").symlink_to(outside, target_is_directory=True)

    with pytest.raises(BacktestArtifactError, match="escaped data root"):
        write_bundle(data_root)
