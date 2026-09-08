"""Atomic, immutable, integrity-checked backtest artifact storage."""

import hashlib
import json
import os
import shutil
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]

from quantos.backtest.exceptions import (
    BacktestArtifactConflictError,
    BacktestArtifactError,
    BacktestArtifactIntegrityError,
)
from quantos.backtest.models import BacktestRunResult
from quantos.backtest.performance_models import (
    EQUITY_CURVE_SCHEMA_VERSION,
    BacktestArtifactMetadata,
    BacktestArtifactType,
    BacktestMetrics,
    CorporateActionAppliedEvent,
    EquityCurve,
    EquityPoint,
    PersistedBacktestRun,
)
from quantos.backtest.sizing import PositionSizingDecision
from quantos.data.snapshot.hashing import canonical_json_bytes

_DECIMAL_TYPE = pa.decimal128(38, 18)
_EQUITY_SCHEMA = pa.schema(
    [
        pa.field("timestamp", pa.timestamp("us", tz="UTC"), nullable=False),
        pa.field("cash", _DECIMAL_TYPE, nullable=False),
        pa.field("market_value", _DECIMAL_TYPE, nullable=False),
        pa.field("equity", _DECIMAL_TYPE, nullable=False),
        pa.field("realized_pnl", _DECIMAL_TYPE, nullable=False),
        pa.field("unrealized_pnl", _DECIMAL_TYPE, nullable=False),
    ]
)


@dataclass(frozen=True, slots=True)
class BacktestArtifactBundle:
    """Newly finalized artifacts that can be safely removed on DB failure."""

    metadata: tuple[BacktestArtifactMetadata, ...]
    run_directory: Path


class BacktestArtifactStore:
    """Store only below `<data_root>/backtests/<run_uuid>/`."""

    def __init__(self, data_root: Path) -> None:
        self._data_root = data_root.resolve()
        self._backtests_root = self._data_root / "backtests"
        self._staging_root = self._data_root / ".backtest-staging"

    def write_success(
        self,
        *,
        run: PersistedBacktestRun,
        metrics: BacktestMetrics,
        curve: EquityCurve,
        execution_result: BacktestRunResult | None = None,
        corporate_action_events: tuple[CorporateActionAppliedEvent, ...] = (),
        position_sizing_decisions: tuple[PositionSizingDecision, ...] = (),
    ) -> BacktestArtifactBundle:
        if run.result_hash is None:
            raise BacktestArtifactError("Successful artifacts require result_hash.")
        if curve.run_id != run.run_id or metrics.run_id != run.run_id:
            raise BacktestArtifactError("Artifact input run identities differ.")
        self._ensure_safe_root(self._backtests_root)
        self._ensure_safe_root(self._staging_root)
        final_directory = self._safe_run_directory(run.run_id)
        staging_directory = self._staging_root.resolve() / str(run.run_id)
        if final_directory.exists() or staging_directory.exists():
            raise BacktestArtifactConflictError(
                "Backtest artifact directory already exists."
            )
        staging_directory.mkdir(parents=True, exist_ok=False)
        try:
            equity_path = staging_directory / "equity_curve.parquet"
            result_path = staging_directory / "result.json"
            self._write_equity(equity_path, run, curve)
            self._write_result(
                result_path,
                run,
                metrics,
                curve,
                execution_result,
                corporate_action_events,
                position_sizing_decisions,
            )
            equity_hash = self._sha256(equity_path)
            result_hash = self._sha256(result_path)
            self._validate_equity_file(equity_path, run, curve)
            self._validate_result_file(result_path, run, metrics)
            self._backtests_root.mkdir(parents=True, exist_ok=True)
            os.replace(staging_directory, final_directory)
        except Exception:
            if staging_directory.exists():
                shutil.rmtree(staging_directory)
            raise
        relative_root = Path("backtests") / str(run.run_id)
        metadata = (
            BacktestArtifactMetadata(
                run_id=run.run_id,
                artifact_type=BacktestArtifactType.EQUITY_CURVE,
                relative_path=(relative_root / "equity_curve.parquet").as_posix(),
                content_hash=equity_hash,
                schema_version=EQUITY_CURVE_SCHEMA_VERSION,
                record_count=len(curve.points),
            ),
            BacktestArtifactMetadata(
                run_id=run.run_id,
                artifact_type=BacktestArtifactType.RESULT_SUMMARY,
                relative_path=(relative_root / "result.json").as_posix(),
                content_hash=result_hash,
                schema_version=(4 if position_sizing_decisions else 3),
                record_count=1,
            ),
        )
        return BacktestArtifactBundle(metadata=metadata, run_directory=final_directory)

    def validate(self, metadata: BacktestArtifactMetadata) -> Path:
        path = self._resolve_metadata_path(metadata)
        if not path.is_file():
            raise BacktestArtifactIntegrityError("Backtest artifact is missing.")
        if self._sha256(path) != metadata.content_hash:
            raise BacktestArtifactIntegrityError("Backtest artifact hash mismatch.")
        if metadata.artifact_type is BacktestArtifactType.EQUITY_CURVE:
            try:
                parquet = pq.ParquetFile(path)
            except (pa.ArrowException, OSError) as error:
                raise BacktestArtifactIntegrityError(
                    "Equity artifact is not a readable Parquet file."
                ) from error
            file_metadata = parquet.schema_arrow.metadata or {}
            if file_metadata.get(b"quantos_schema") != b"backtest_equity_curve":
                raise BacktestArtifactIntegrityError(
                    "Equity artifact schema identity is invalid."
                )
            if (
                file_metadata.get(b"schema_version")
                != str(EQUITY_CURVE_SCHEMA_VERSION).encode()
            ):
                raise BacktestArtifactIntegrityError(
                    "Equity artifact schema version is unsupported."
                )
            if file_metadata.get(b"run_id") != str(metadata.run_id).encode():
                raise BacktestArtifactIntegrityError(
                    "Equity artifact run identity is invalid."
                )
            if parquet.schema_arrow.remove_metadata() != _EQUITY_SCHEMA:
                raise BacktestArtifactIntegrityError(
                    "Equity artifact columns or numeric types are invalid."
                )
            if parquet.metadata.num_rows != metadata.record_count:
                raise BacktestArtifactIntegrityError(
                    "Equity artifact record count mismatch."
                )
        else:
            try:
                document = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as error:
                raise BacktestArtifactIntegrityError(
                    "Result summary artifact is invalid."
                ) from error
            if document.get("schema_version") != metadata.schema_version:
                raise BacktestArtifactIntegrityError(
                    "Result summary schema version is unsupported."
                )
        return path

    def load_equity_curve(
        self,
        metadata: BacktestArtifactMetadata,
        *,
        initial_equity: Decimal,
    ) -> EquityCurve:
        if metadata.artifact_type is not BacktestArtifactType.EQUITY_CURVE:
            raise BacktestArtifactError("Artifact is not an Equity Curve.")
        path = self.validate(metadata)
        try:
            table = pq.read_table(path)
            rows = table.to_pylist()
            points = tuple(EquityPoint.model_validate(row) for row in rows)
        except (pa.ArrowException, OSError, ValueError) as error:
            raise BacktestArtifactIntegrityError(
                "Equity Curve content is invalid."
            ) from error
        if not points:
            raise BacktestArtifactIntegrityError("Equity Curve cannot be empty.")
        return EquityCurve(
            run_id=metadata.run_id,
            points=points,
            initial_equity=initial_equity,
            final_equity=points[-1].equity,
            start=points[0].timestamp,
            end=points[-1].timestamp,
        )

    def cleanup_new_bundle(self, bundle: BacktestArtifactBundle) -> None:
        expected = self._safe_run_directory(bundle.metadata[0].run_id)
        if bundle.run_directory.resolve() != expected:
            raise BacktestArtifactError("Refusing unsafe artifact cleanup.")
        if expected.exists():
            shutil.rmtree(expected)

    def _write_equity(
        self, path: Path, run: PersistedBacktestRun, curve: EquityCurve
    ) -> None:
        if len(curve.points) < 1:
            raise BacktestArtifactError("Equity Curve cannot be empty.")
        metadata = {
            b"quantos_schema": b"backtest_equity_curve",
            b"schema_version": str(EQUITY_CURVE_SCHEMA_VERSION).encode(),
            b"run_id": str(run.run_id).encode(),
            b"input_hash": run.input_hash.encode(),
            b"result_hash": str(run.result_hash).encode(),
        }
        schema = _EQUITY_SCHEMA.with_metadata(metadata)
        try:
            table = pa.Table.from_pylist(
                [point.model_dump() for point in curve.points], schema=schema
            )
            pq.write_table(table, path, compression="zstd")
        except (pa.ArrowException, OSError, ValueError) as error:
            raise BacktestArtifactError(
                "Equity Curve artifact could not be written safely."
            ) from error

    @staticmethod
    def _write_result(
        path: Path,
        run: PersistedBacktestRun,
        metrics: BacktestMetrics,
        curve: EquityCurve,
        execution_result: BacktestRunResult | None = None,
        corporate_action_events: tuple[CorporateActionAppliedEvent, ...] = (),
        position_sizing_decisions: tuple[PositionSizingDecision, ...] = (),
    ) -> None:
        action_accounting = (
            None
            if execution_result is None
            else {
                "mode": execution_result.corporate_action_accounting.value,
                "accounting_version": (
                    execution_result.corporate_action_accounting_version
                ),
                "action_component_hash": (
                    execution_result.corporate_action_component_hash
                ),
                "applied_count": execution_result.corporate_actions_applied,
                "dividend_count": execution_result.dividends_applied,
                "split_count": execution_result.splits_applied,
                "total_dividend_income": str(execution_result.dividend_income),
                "events": [
                    event.model_dump(mode="json") for event in corporate_action_events
                ],
            }
        )
        document: dict[str, object] = {
            "analytics_version": metrics.analytics_version,
            "corporate_action_accounting": action_accounting,
            "config_hash": run.config_hash,
            "dataset_snapshot_hash": run.dataset_snapshot_hash,
            "dataset_snapshot_id": str(run.dataset_snapshot_id),
            "execution_costs": {
                "commission_model": run.commission_model.value,
                "commission_rate": str(run.commission_rate),
                "execution_cost_hash": run.execution_cost_hash,
                "model_version": run.execution_cost_version,
                "slippage_bps": str(run.slippage_bps),
                "slippage_model": run.slippage_model.value,
            },
            "execution_cost_summary": {
                "total_commission": str(run.total_commission),
                "total_execution_cost": str(run.total_execution_cost),
                "total_slippage_cost": str(run.total_slippage_cost),
            },
            "end_equity": str(curve.final_equity),
            "input_hash": run.input_hash,
            "metrics_hash": metrics.metrics_hash,
            "result_hash": run.result_hash,
            "run_id": str(run.run_id),
            "schema_version": (4 if position_sizing_decisions else 3),
            "status": run.status.value,
            "strategy_code_hash": run.strategy_code_hash,
            "strategy_spec_hash": run.strategy_spec_hash,
            "strategy_version_id": str(run.strategy_version_id),
            "processed_bars": run.processed_bars,
            "trades_count": run.trades_count,
            "total_return": str(metrics.total_return),
            "max_drawdown": str(metrics.max_drawdown),
        }
        if position_sizing_decisions:
            document["position_sizing"] = {
                "semantics_version": 1,
                "decisions": [
                    item.model_dump(mode="json") for item in position_sizing_decisions
                ],
            }
        try:
            path.write_bytes(canonical_json_bytes(document))
        except (OSError, TypeError, ValueError) as error:
            raise BacktestArtifactError(
                "Result summary artifact could not be written safely."
            ) from error

    @staticmethod
    def _validate_equity_file(
        path: Path, run: PersistedBacktestRun, curve: EquityCurve
    ) -> None:
        parquet = pq.ParquetFile(path)
        metadata = parquet.schema_arrow.metadata or {}
        expected = {
            b"quantos_schema": b"backtest_equity_curve",
            b"schema_version": str(EQUITY_CURVE_SCHEMA_VERSION).encode(),
            b"run_id": str(run.run_id).encode(),
            b"input_hash": run.input_hash.encode(),
            b"result_hash": str(run.result_hash).encode(),
        }
        if any(metadata.get(key) != value for key, value in expected.items()):
            raise BacktestArtifactIntegrityError(
                "Equity artifact metadata validation failed."
            )
        if parquet.metadata.num_rows != len(curve.points):
            raise BacktestArtifactIntegrityError(
                "Equity artifact row validation failed."
            )

    @staticmethod
    def _validate_result_file(
        path: Path, run: PersistedBacktestRun, metrics: BacktestMetrics
    ) -> None:
        document = json.loads(path.read_text(encoding="utf-8"))
        if (
            document.get("run_id") != str(run.run_id)
            or document.get("input_hash") != run.input_hash
            or document.get("result_hash") != run.result_hash
            or document.get("metrics_hash") != metrics.metrics_hash
            or document.get("analytics_version") != metrics.analytics_version
            or document.get("execution_costs", {}).get("execution_cost_hash")
            != run.execution_cost_hash
            or document.get("execution_cost_summary", {}).get("total_execution_cost")
            != str(run.total_execution_cost)
        ):
            raise BacktestArtifactIntegrityError("Result summary validation failed.")

    def _resolve_metadata_path(self, metadata: BacktestArtifactMetadata) -> Path:
        expected_prefix = Path("backtests") / str(metadata.run_id)
        relative = Path(metadata.relative_path)
        if relative.parent != expected_prefix:
            raise BacktestArtifactIntegrityError("Artifact path identity is invalid.")
        path = (self._data_root / relative).resolve()
        expected_parent = self._safe_run_directory(metadata.run_id)
        if path.parent != expected_parent:
            raise BacktestArtifactIntegrityError("Artifact path escaped its run root.")
        return path

    def _safe_run_directory(self, run_id: UUID) -> Path:
        resolved_root = self._backtests_root.resolve()
        if resolved_root.parent != self._data_root:
            raise BacktestArtifactError("Backtest artifact root escaped data root.")
        path = (resolved_root / str(run_id)).resolve()
        if path.parent != resolved_root:
            raise BacktestArtifactError("Backtest artifact path escaped its root.")
        return path

    def _ensure_safe_root(self, root: Path) -> None:
        if root.resolve().parent != self._data_root:
            raise BacktestArtifactError("Backtest artifact root escaped data root.")

    @staticmethod
    def _sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
