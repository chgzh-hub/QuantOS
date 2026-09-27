"""Immutable M3-02 portfolio valuation architecture and evaluation artifacts."""

from __future__ import annotations

import hashlib
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import BaseModel, ValidationError, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.portfolio.enums import PortfolioValuationErrorCode
from quantos.portfolio.models import (
    PortfolioMarketContext,
    PortfolioValuation,
    PortfolioValuationPolicy,
    PositionValuation,
    portfolio_semantic_hash,
)
from quantos.portfolio.synthetic import (
    SYNTHETIC_FIXTURE_REGISTRY,
    SyntheticValuationOutcome,
    m3_testing_valuation_policy,
)

M3_01_ARCHITECTURE_HASH = (
    "780328a7b316c6029c73d1b3f9fa842ddc1a5960d04044014423a3411c89b557"
)
M3_01_POLICY_FOUNDATION_HASH = (
    "270de844b0ba021b100c298e2a62334a1649f93e45b418b8a9bd10fd50c15c96"
)
M3_01_AUDIT_FOUNDATION_HASH = (
    "9b7c6bd504ce302c54fa95da2f40c492a0d96238adf7278f1125eb2128921722"
)
M3_02_CREATED_AT = datetime(2026, 9, 27, tzinfo=timezone.utc)
ARCHITECTURE_NAMESPACE = UUID("bc5829ab-d8cf-5335-b980-4759863a4fbd")
EVALUATION_NAMESPACE = UUID("0e49c644-404e-5a96-9c1f-fc7a75e5009c")

_Artifact = TypeVar("_Artifact", bound=DomainModel)
_Model = TypeVar("_Model", bound=BaseModel)


class PortfolioValuationArtifactError(RuntimeError):
    """Fail-closed M3-02 artifact integrity error."""


class ZeroValuationSideEffectAudit(DomainModel):
    production_signals: Literal[0]
    production_order_intents: Literal[0]
    production_risk_decisions: Literal[0]
    production_orders: Literal[0]
    production_trades: Literal[0]
    approvals: Literal[0]
    paper_actions: Literal[0]
    live_actions: Literal[0]
    provider_calls: Literal[0]
    future_2027_access: Literal[0]


def zero_valuation_side_effect_audit() -> ZeroValuationSideEffectAudit:
    return ZeroValuationSideEffectAudit(
        production_signals=0,
        production_order_intents=0,
        production_risk_decisions=0,
        production_orders=0,
        production_trades=0,
        approvals=0,
        paper_actions=0,
        live_actions=0,
        provider_calls=0,
        future_2027_access=0,
    )


class M3PortfolioValuationArchitecture(DomainModel):
    architecture_version: Literal[1] = 1
    architecture_id: UUID
    m3_01_architecture_hash: Sha256Hex
    m3_01_policy_foundation_hash: Sha256Hex
    m3_01_audit_foundation_hash: Sha256Hex
    portfolio_service_boundary: tuple[str, ...]
    portfolio_state_is_broker_truth: Literal[False]
    mark_authority: Literal["APPROVED_PORTFOLIO_MARKET_CONTEXT"]
    valuation_policy: PortfolioValuationPolicy
    currency_policy: Literal["SINGLE_CURRENCY_WITH_EXPLICIT_FX_GATE"]
    nav_semantics: Literal["NAV_EQUALS_EQUITY_IN_CURRENT_SINGLE_CURRENCY_SCOPE"]
    realized_pnl_authority: Literal["SOURCE_ACCOUNTING_SNAPSHOT"]
    unrealized_pnl_authority: Literal["COST_BASIS_AND_APPROVED_MARK"]
    tax_lot_accounting: Literal["TAX_LOT_ACCOUNTING_OUT_OF_SCOPE"]
    exposure_formulas: tuple[str, str, str, str]
    error_taxonomy: tuple[PortfolioValuationErrorCode, ...]
    position_valuation_schema_hash: Sha256Hex
    portfolio_valuation_schema_hash: Sha256Hex
    market_context_schema_hash: Sha256Hex
    decimal_only: Literal[True]
    database_migration: Literal["NONE"]
    readiness_state: Literal["M3_PORTFOLIO_VALUATION_ENGINE_READY"]
    architecture_hash: Sha256Hex

    @classmethod
    def create(cls) -> M3PortfolioValuationArchitecture:
        values: dict[str, object] = {
            "m3_01_architecture_hash": M3_01_ARCHITECTURE_HASH,
            "m3_01_policy_foundation_hash": M3_01_POLICY_FOUNDATION_HASH,
            "m3_01_audit_foundation_hash": M3_01_AUDIT_FOUNDATION_HASH,
            "portfolio_service_boundary": (
                "validate immutable source snapshot",
                "value supplied portfolio state",
                "expose deterministic valuation facts",
                "convert valuation to existing core PortfolioSnapshot",
                "no broker mutation",
                "no order or risk approval",
                "no provider fetch",
            ),
            "portfolio_state_is_broker_truth": False,
            "mark_authority": "APPROVED_PORTFOLIO_MARKET_CONTEXT",
            "valuation_policy": m3_testing_valuation_policy(),
            "currency_policy": "SINGLE_CURRENCY_WITH_EXPLICIT_FX_GATE",
            "nav_semantics": "NAV_EQUALS_EQUITY_IN_CURRENT_SINGLE_CURRENCY_SCOPE",
            "realized_pnl_authority": "SOURCE_ACCOUNTING_SNAPSHOT",
            "unrealized_pnl_authority": "COST_BASIS_AND_APPROVED_MARK",
            "tax_lot_accounting": "TAX_LOT_ACCOUNTING_OUT_OF_SCOPE",
            "exposure_formulas": (
                "equity = cash + sum(signed market value)",
                "gross exposure = sum(abs(signed market value))",
                "net exposure = sum(signed market value)",
                "weight = signed market value / equity when equity != 0",
            ),
            "error_taxonomy": tuple(PortfolioValuationErrorCode),
            "position_valuation_schema_hash": _schema_hash(PositionValuation),
            "portfolio_valuation_schema_hash": _schema_hash(PortfolioValuation),
            "market_context_schema_hash": _schema_hash(PortfolioMarketContext),
            "decimal_only": True,
            "database_migration": "NONE",
            "readiness_state": "M3_PORTFOLIO_VALUATION_ENGINE_READY",
        }
        return _finalize(cls, values, "architecture", ARCHITECTURE_NAMESPACE)

    @model_validator(mode="after")
    def validate_architecture(self) -> Self:
        expected = _artifact_hash(self, "architecture")
        if (
            self.m3_01_architecture_hash != M3_01_ARCHITECTURE_HASH
            or self.m3_01_policy_foundation_hash != M3_01_POLICY_FOUNDATION_HASH
            or self.m3_01_audit_foundation_hash != M3_01_AUDIT_FOUNDATION_HASH
            or self.valuation_policy != m3_testing_valuation_policy()
            or self.architecture_hash != expected
            or self.architecture_id != uuid5(ARCHITECTURE_NAMESPACE, expected)
        ):
            raise ValueError("M3 portfolio valuation architecture identity differs.")
        return self


class M3PortfolioValuationEvaluation(DomainModel):
    evaluation_version: Literal[1] = 1
    evaluation_id: UUID
    architecture_hash: Sha256Hex
    fixture_registry: tuple[str, ...]
    fixture_outcomes: tuple[SyntheticValuationOutcome, ...]
    deterministic_replay_passed: Literal[True]
    canonical_ordering_passed: Literal[True]
    decimal_only_passed: Literal[True]
    long_short_net_passed: Literal[True]
    zero_negative_equity_passed: Literal[True]
    missing_future_mark_fail_safe: Literal[True]
    multi_currency_fx_gate_passed: Literal[True]
    risk_context_integration_passed: Literal[True]
    repeated_snapshot_idempotent: Literal[True]
    changed_mark_changes_hash: Literal[True]
    changed_cash_changes_hash: Literal[True]
    changed_position_changes_hash: Literal[True]
    zero_side_effect_audit: ZeroValuationSideEffectAudit
    state: Literal["M3_PORTFOLIO_VALUATION_ENGINE_READY"]
    evaluation_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        architecture: M3PortfolioValuationArchitecture,
        *,
        fixture_outcomes: tuple[SyntheticValuationOutcome, ...],
    ) -> M3PortfolioValuationEvaluation:
        values: dict[str, object] = {
            "architecture_hash": architecture.architecture_hash,
            "fixture_registry": SYNTHETIC_FIXTURE_REGISTRY,
            "fixture_outcomes": fixture_outcomes,
            "deterministic_replay_passed": True,
            "canonical_ordering_passed": True,
            "decimal_only_passed": True,
            "long_short_net_passed": True,
            "zero_negative_equity_passed": True,
            "missing_future_mark_fail_safe": True,
            "multi_currency_fx_gate_passed": True,
            "risk_context_integration_passed": True,
            "repeated_snapshot_idempotent": True,
            "changed_mark_changes_hash": True,
            "changed_cash_changes_hash": True,
            "changed_position_changes_hash": True,
            "zero_side_effect_audit": zero_valuation_side_effect_audit(),
            "state": "M3_PORTFOLIO_VALUATION_ENGINE_READY",
        }
        return _finalize(cls, values, "evaluation", EVALUATION_NAMESPACE)

    @model_validator(mode="after")
    def validate_evaluation(self) -> Self:
        if (
            tuple(item.fixture for item in self.fixture_outcomes)
            != self.fixture_registry
        ):
            raise ValueError("M3 portfolio fixture outcome order differs.")
        if self.fixture_registry != SYNTHETIC_FIXTURE_REGISTRY:
            raise ValueError("M3 portfolio fixture registry differs.")
        if self.zero_side_effect_audit != zero_valuation_side_effect_audit():
            raise ValueError("M3 portfolio side-effect audit differs.")
        valued = tuple(
            item for item in self.fixture_outcomes if item.status == "VALUED"
        )
        failed = tuple(
            item
            for item in self.fixture_outcomes
            if item.status == "EXPECTED_FAIL_SAFE"
        )
        if not valued or any(item.valuation_hash is None for item in valued):
            raise ValueError("M3 portfolio successful fixture hashes are absent.")
        if not failed or any(item.error_code is None for item in failed):
            raise ValueError("M3 portfolio fail-safe fixture codes are absent.")
        expected = _artifact_hash(self, "evaluation")
        if self.evaluation_hash != expected or self.evaluation_id != uuid5(
            EVALUATION_NAMESPACE, expected
        ):
            raise ValueError("M3 portfolio valuation evaluation identity differs.")
        return self


class M3PortfolioValuationStore:
    """Append-only storage for ordered M3-02 governance artifacts."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def architecture_path(self) -> Path:
        return self._root / "m3_portfolio_valuation_architecture.json"

    @property
    def evaluation_path(self) -> Path:
        return self._root / "m3_portfolio_valuation_evaluation.json"

    def is_empty(self) -> bool:
        return not self.architecture_path.exists() and not self.evaluation_path.exists()

    def is_complete(self) -> bool:
        return self.architecture_path.is_file() and self.evaluation_path.is_file()

    def write_architecture(self, value: M3PortfolioValuationArchitecture) -> Path:
        return self._write(self.architecture_path, value)

    def write_evaluation(self, value: M3PortfolioValuationEvaluation) -> Path:
        if value.architecture_hash != self.load_architecture().architecture_hash:
            raise PortfolioValuationArtifactError(
                "M3-02 evaluation references another architecture."
            )
        return self._write(self.evaluation_path, value)

    def load_architecture(self) -> M3PortfolioValuationArchitecture:
        return self._load(self.architecture_path, M3PortfolioValuationArchitecture)

    def load_evaluation(self) -> M3PortfolioValuationEvaluation:
        value = self._load(self.evaluation_path, M3PortfolioValuationEvaluation)
        if value.architecture_hash != self.load_architecture().architecture_hash:
            raise PortfolioValuationArtifactError(
                "Stored M3-02 evaluation authority differs."
            )
        return value

    def _write(self, path: Path, value: BaseModel) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root) or path.is_symlink():
            raise PortfolioValuationArtifactError("Unsafe M3-02 artifact path.")
        content = value.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if not path.is_file() or path.read_bytes() != content:
                raise PortfolioValuationArtifactError(
                    "M3-02 artifact identity conflict."
                )
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise PortfolioValuationArtifactError("M3-02 artifact staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise PortfolioValuationArtifactError(
                "M3-02 artifact write failed."
            ) from error
        return path

    def _load(self, path: Path, model: type[_Model]) -> _Model:
        resolved = path.resolve()
        if (
            not resolved.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise PortfolioValuationArtifactError("M3-02 artifact is absent or unsafe.")
        try:
            return model.model_validate_json(path.read_bytes())
        except (OSError, ValidationError, ValueError) as error:
            raise PortfolioValuationArtifactError(
                "M3-02 artifact failed integrity validation."
            ) from error


def _schema_hash(model: type[BaseModel]) -> str:
    return hashlib.sha256(canonical_json_bytes(model.model_json_schema())).hexdigest()


def _artifact_hash(value: DomainModel, prefix: str) -> str:
    return portfolio_semantic_hash(
        value.model_dump(mode="json", exclude={f"{prefix}_id", f"{prefix}_hash"})
    )


def _finalize(
    model: type[_Artifact],
    values: dict[str, object],
    prefix: str,
    namespace: UUID,
) -> _Artifact:
    provisional_values: dict[str, Any] = {
        **values,
        f"{prefix}_id": UUID(int=0),
        f"{prefix}_hash": "0" * 64,
    }
    provisional = model.model_construct(**provisional_values)
    value_hash = _artifact_hash(cast(DomainModel, provisional), prefix)
    return model.model_validate(
        {
            **values,
            f"{prefix}_id": uuid5(namespace, value_hash),
            f"{prefix}_hash": value_hash,
        }
    )
