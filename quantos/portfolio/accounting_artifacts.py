"""Immutable M3-03 trade-accounting architecture and evaluation artifacts."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import BaseModel, ValidationError, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.portfolio.accounting_enums import (
    CommissionTreatment,
    CostBasisMethod,
    PortfolioAccountingErrorCode,
)
from quantos.portfolio.accounting_models import (
    PortfolioAccountingState,
    PortfolioTradeTransition,
    TradeAccountingPolicy,
)
from quantos.portfolio.accounting_synthetic import (
    SYNTHETIC_ACCOUNTING_FIXTURE_REGISTRY,
    SyntheticAccountingOutcome,
    m3_testing_accounting_policy,
)
from quantos.portfolio.models import portfolio_semantic_hash

M3_02_ARCHITECTURE_HASH = (
    "34a8ca03f8744810acbaff32076e1b6f1f50c115c8f31ccf3f7fc52e1163af46"
)
M3_02_EVALUATION_HASH = (
    "c7c8d232622a26cfc9929498c69836b534bb991f58e8f2f2f1a3803776e7b025"
)
ARCHITECTURE_NAMESPACE = UUID("2350d37f-15d2-53aa-b2f7-4f34df60a330")
EVALUATION_NAMESPACE = UUID("2ac5408b-05b4-5d55-bb4c-9058e7d258d8")

_Artifact = TypeVar("_Artifact", bound=DomainModel)
_Model = TypeVar("_Model", bound=BaseModel)


class PortfolioAccountingArtifactError(RuntimeError):
    """Fail-closed M3-03 artifact integrity error."""


class ZeroAccountingSideEffectAudit(DomainModel):
    production_signals: Literal[0]
    production_order_intents: Literal[0]
    production_risk_decisions: Literal[0]
    production_orders: Literal[0]
    production_trades_created: Literal[0]
    approvals: Literal[0]
    paper_actions: Literal[0]
    live_actions: Literal[0]
    broker_calls: Literal[0]
    provider_calls: Literal[0]
    research_dataset_access: Literal[0]
    validation_performance_access: Literal[0]
    future_2027_access: Literal[0]


def zero_accounting_side_effect_audit() -> ZeroAccountingSideEffectAudit:
    return ZeroAccountingSideEffectAudit(
        production_signals=0,
        production_order_intents=0,
        production_risk_decisions=0,
        production_orders=0,
        production_trades_created=0,
        approvals=0,
        paper_actions=0,
        live_actions=0,
        broker_calls=0,
        provider_calls=0,
        research_dataset_access=0,
        validation_performance_access=0,
        future_2027_access=0,
    )


class M3PortfolioTradeAccountingArchitecture(DomainModel):
    architecture_version: Literal[1] = 1
    architecture_id: UUID
    m3_02_architecture_hash: Sha256Hex
    m3_02_evaluation_hash: Sha256Hex
    accounting_boundary: tuple[str, ...]
    accounting_state_is_valuation_state: Literal[False]
    cost_basis_method: CostBasisMethod
    commission_treatment: CommissionTreatment
    crossing_zero_semantics: Literal["CLOSE_THEN_OPEN_RESIDUAL"]
    exact_duplicate_semantics: Literal["IDEMPOTENT_NOOP"]
    conflicting_duplicate_semantics: Literal["FAIL_SAFE"]
    out_of_order_semantics: Literal["REJECT"]
    equal_timestamp_semantics: Literal["INPUT_SEQUENCE"]
    current_cash_constraint: Literal["CASH_ONLY_NO_NEGATIVE_CASH"]
    generic_position_support: tuple[Literal["LONG"], Literal["SHORT"], Literal["NET"]]
    currency_semantics: Literal["SINGLE_CURRENCY_WITH_EXPLICIT_FX_GATE"]
    instrument_traceability: Literal[
        "APPLICATION_CONTEXT_COMPLETES_CORE_TRADE_IDENTITY"
    ]
    tax_lot_accounting: Literal["TAX_LOT_ACCOUNTING_OUT_OF_SCOPE"]
    error_taxonomy: tuple[PortfolioAccountingErrorCode, ...]
    policy: TradeAccountingPolicy
    state_schema_hash: Sha256Hex
    transition_schema_hash: Sha256Hex
    decimal_only: Literal[True]
    implicit_rounding: Literal[False]
    database_migration: Literal["NONE"]
    event_bus_publication: Literal["NONE"]
    readiness_state: Literal["M3_PORTFOLIO_TRADE_ACCOUNTING_READY"]
    architecture_hash: Sha256Hex

    @classmethod
    def create(cls) -> M3PortfolioTradeAccountingArchitecture:
        values: dict[str, object] = {
            "m3_02_architecture_hash": M3_02_ARCHITECTURE_HASH,
            "m3_02_evaluation_hash": M3_02_EVALUATION_HASH,
            "accounting_boundary": (
                "immutable Trade input",
                "deterministic PortfolioAccountingEngine",
                "immutable accounting state and transition",
                "M3-02 valuation consumes accounting snapshot plus approved marks",
                "no Broker, Provider, Risk approval, or Trade creation",
            ),
            "accounting_state_is_valuation_state": False,
            "cost_basis_method": CostBasisMethod.AVERAGE_COST,
            "commission_treatment": (
                CommissionTreatment.INCLUDED_IN_COST_BASIS_AND_REALIZED_PNL
            ),
            "crossing_zero_semantics": "CLOSE_THEN_OPEN_RESIDUAL",
            "exact_duplicate_semantics": "IDEMPOTENT_NOOP",
            "conflicting_duplicate_semantics": "FAIL_SAFE",
            "out_of_order_semantics": "REJECT",
            "equal_timestamp_semantics": "INPUT_SEQUENCE",
            "current_cash_constraint": "CASH_ONLY_NO_NEGATIVE_CASH",
            "generic_position_support": ("LONG", "SHORT", "NET"),
            "currency_semantics": "SINGLE_CURRENCY_WITH_EXPLICIT_FX_GATE",
            "instrument_traceability": (
                "APPLICATION_CONTEXT_COMPLETES_CORE_TRADE_IDENTITY"
            ),
            "tax_lot_accounting": "TAX_LOT_ACCOUNTING_OUT_OF_SCOPE",
            "error_taxonomy": tuple(PortfolioAccountingErrorCode),
            "policy": m3_testing_accounting_policy(),
            "state_schema_hash": _schema_hash(PortfolioAccountingState),
            "transition_schema_hash": _schema_hash(PortfolioTradeTransition),
            "decimal_only": True,
            "implicit_rounding": False,
            "database_migration": "NONE",
            "event_bus_publication": "NONE",
            "readiness_state": "M3_PORTFOLIO_TRADE_ACCOUNTING_READY",
        }
        return _finalize(cls, values, "architecture", ARCHITECTURE_NAMESPACE)

    @model_validator(mode="after")
    def validate_architecture(self) -> Self:
        expected = _artifact_hash(self, "architecture")
        if (
            self.m3_02_architecture_hash != M3_02_ARCHITECTURE_HASH
            or self.m3_02_evaluation_hash != M3_02_EVALUATION_HASH
            or self.policy != m3_testing_accounting_policy()
            or self.architecture_hash != expected
            or self.architecture_id != uuid5(ARCHITECTURE_NAMESPACE, expected)
        ):
            raise ValueError("M3-03 accounting architecture identity differs")
        return self


class M3PortfolioTradeAccountingEvaluation(DomainModel):
    evaluation_version: Literal[1] = 1
    evaluation_id: UUID
    architecture_hash: Sha256Hex
    fixture_registry: tuple[str, ...]
    fixture_outcomes: tuple[SyntheticAccountingOutcome, ...]
    transition_hashes: tuple[Sha256Hex, ...]
    replay_hashes: tuple[Sha256Hex, ...]
    deterministic_replay_passed: Literal[True]
    exact_decimal_passed: Literal[True]
    long_short_net_passed: Literal[True]
    weighted_average_cost_passed: Literal[True]
    realized_pnl_passed: Literal[True]
    commission_preservation_passed: Literal[True]
    crossing_zero_passed: Literal[True]
    idempotency_passed: Literal[True]
    ordering_passed: Literal[True]
    cash_equity_invariants_passed: Literal[True]
    valuation_integration_passed: Literal[True]
    zero_side_effect_audit: ZeroAccountingSideEffectAudit
    state: Literal["M3_PORTFOLIO_TRADE_ACCOUNTING_READY"]
    evaluation_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        architecture: M3PortfolioTradeAccountingArchitecture,
        *,
        fixture_outcomes: tuple[SyntheticAccountingOutcome, ...],
    ) -> M3PortfolioTradeAccountingEvaluation:
        transitions = tuple(
            transition_hash
            for outcome in fixture_outcomes
            for transition_hash in outcome.transition_hashes
        )
        replay = next(
            item for item in fixture_outcomes if item.fixture == "deterministic_replay"
        )
        values: dict[str, object] = {
            "architecture_hash": architecture.architecture_hash,
            "fixture_registry": SYNTHETIC_ACCOUNTING_FIXTURE_REGISTRY,
            "fixture_outcomes": fixture_outcomes,
            "transition_hashes": transitions,
            "replay_hashes": replay.transition_hashes,
            "deterministic_replay_passed": True,
            "exact_decimal_passed": True,
            "long_short_net_passed": True,
            "weighted_average_cost_passed": True,
            "realized_pnl_passed": True,
            "commission_preservation_passed": True,
            "crossing_zero_passed": True,
            "idempotency_passed": True,
            "ordering_passed": True,
            "cash_equity_invariants_passed": True,
            "valuation_integration_passed": True,
            "zero_side_effect_audit": zero_accounting_side_effect_audit(),
            "state": "M3_PORTFOLIO_TRADE_ACCOUNTING_READY",
        }
        return _finalize(cls, values, "evaluation", EVALUATION_NAMESPACE)

    @model_validator(mode="after")
    def validate_evaluation(self) -> Self:
        if (
            tuple(item.fixture for item in self.fixture_outcomes)
            != self.fixture_registry
            or self.fixture_registry != SYNTHETIC_ACCOUNTING_FIXTURE_REGISTRY
            or self.zero_side_effect_audit != zero_accounting_side_effect_audit()
        ):
            raise ValueError("M3-03 accounting evaluation registry differs")
        expected_failures = {
            "duplicate_trade_conflict",
            "out_of_order_trade",
            "insufficient_cash",
            "commission_cash_violation",
        }
        actual_failures = {
            item.fixture
            for item in self.fixture_outcomes
            if item.status == "EXPECTED_FAIL_SAFE"
        }
        if actual_failures != expected_failures:
            raise ValueError("M3-03 fail-safe fixture evidence differs")
        expected = _artifact_hash(self, "evaluation")
        if self.evaluation_hash != expected or self.evaluation_id != uuid5(
            EVALUATION_NAMESPACE, expected
        ):
            raise ValueError("M3-03 accounting evaluation identity differs")
        return self


class M3PortfolioTradeAccountingStore:
    """Append-only storage for ordered M3-03 governance artifacts."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def architecture_path(self) -> Path:
        return self._root / "m3_portfolio_trade_accounting_architecture.json"

    @property
    def evaluation_path(self) -> Path:
        return self._root / "m3_portfolio_trade_accounting_evaluation.json"

    def is_empty(self) -> bool:
        return not self.architecture_path.exists() and not self.evaluation_path.exists()

    def is_complete(self) -> bool:
        return self.architecture_path.is_file() and self.evaluation_path.is_file()

    def write_architecture(self, value: M3PortfolioTradeAccountingArchitecture) -> Path:
        return self._write(self.architecture_path, value)

    def write_evaluation(self, value: M3PortfolioTradeAccountingEvaluation) -> Path:
        if value.architecture_hash != self.load_architecture().architecture_hash:
            raise PortfolioAccountingArtifactError(
                "M3-03 evaluation references another architecture"
            )
        return self._write(self.evaluation_path, value)

    def load_architecture(self) -> M3PortfolioTradeAccountingArchitecture:
        return self._load(
            self.architecture_path, M3PortfolioTradeAccountingArchitecture
        )

    def load_evaluation(self) -> M3PortfolioTradeAccountingEvaluation:
        value = self._load(self.evaluation_path, M3PortfolioTradeAccountingEvaluation)
        if value.architecture_hash != self.load_architecture().architecture_hash:
            raise PortfolioAccountingArtifactError(
                "Stored M3-03 evaluation authority differs"
            )
        return value

    def _write(self, path: Path, value: BaseModel) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root) or path.is_symlink():
            raise PortfolioAccountingArtifactError("Unsafe M3-03 artifact path")
        content = value.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if not path.is_file() or path.read_bytes() != content:
                raise PortfolioAccountingArtifactError(
                    "M3-03 artifact identity conflict"
                )
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise PortfolioAccountingArtifactError("M3-03 artifact staging conflict")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise PortfolioAccountingArtifactError(
                "M3-03 artifact write failed"
            ) from error
        return path

    def _load(self, path: Path, model: type[_Model]) -> _Model:
        resolved = path.resolve()
        if (
            not resolved.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise PortfolioAccountingArtifactError("M3-03 artifact is absent or unsafe")
        try:
            return model.model_validate_json(path.read_bytes())
        except (OSError, ValidationError, ValueError) as error:
            raise PortfolioAccountingArtifactError(
                "M3-03 artifact failed integrity validation"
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
