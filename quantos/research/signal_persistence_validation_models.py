"""Immutable M1-20 Signal Persistence Validation protocol contracts."""

from __future__ import annotations

import hashlib
from datetime import date, datetime
from typing import Any, Literal, Self, cast
from uuid import UUID, uuid4, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.core.types import NonNegativeDecimal, UtcDateTime
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.exceptions import ResearchProtocolError
from quantos.research.hypothesis_development_protocol import ProtocolRange

SIGNAL_PERSISTENCE_VALIDATION_PROTOCOL_VERSION: Literal[1] = 1
VALIDATION_SEAL_VERSION: Literal[1] = 1
VALIDATION_EXECUTION_AUTHORIZATION_VERSION: Literal[1] = 1
VALIDATION_AUTHORIZATION_VERSION = VALIDATION_EXECUTION_AUTHORIZATION_VERSION
VALIDATION_PROTOCOL_NAMESPACE = UUID("e95ed5fe-a605-4741-9587-f59c6c43d701")

HYPOTHESIS_HASH = (
    "d8bdae09453636f7db2a84232dd44e3fb6406b29ed0983dc1562493e36814b90"
)
DEVELOPMENT_PROTOCOL_HASH = (
    "9923c1b60d79ac9cbc5c0156e31d7e9b29719b856f8de003cc71e0bb09337ccf"
)
DEVELOPMENT_EVALUATION_HASH = (
    "49dfc6fdf3a7b08f9b17088e479beb7e0cc9518a43cc8258828567a8cdc433bf"
)
FOUNDATION_BINDING_HASH = (
    "1164e98a0f4caea70ad3994999a82e968bbe2edd909a05ba74daba5df7f892d3"
)
VALIDATION_SNAPSHOT_HASH = (
    "1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6"
)
SELECTED_PARAMETER_HASH = (
    "1670aeeb9e883eec41cc3e3068bfee4f21619f32c5f726d4aff7e30da0a92379"
)
COMPARATOR_PARAMETER_HASH = (
    "64b40d9f0691caf173489f956f251839ec0ae44e0ce2019340a0f8c325f5fa8b"
)
CANDIDATE_3_PARAMETER_HASH = (
    "89dcd9a9f8659b00a97a3e8906253f6e2dd95b15ed6e0e05204f9d959d0d57e7"
)
EXECUTION_COST_HASH = (
    "62610d477ccd0d90910d7a69837a8f4c1257a252685900814f417d9e7a8cd133"
)
SPY_CANONICAL_V2_HASH = (
    "0b44401739408c82d7dded112a88c4ff553b7326ce444ff6db7c85ce3ed20ec1"
)
STRATEGY_VERSION_ID = UUID("104d10ad-7c67-412d-bec1-e5970ac33c5e")
STRATEGY_SPEC_HASH = (
    "ce2107cdeb37336a3ee35786e5aa5a03fb55acc8b7f64301bc12a952007d3327"
)
STRATEGY_CODE_HASH = (
    "ba29aeebb51723ee9f2a5c18b9a151f2ed95b819bb22d8824799f3cc09a3a2fb"
)
BENCHMARK_VERSION_ID = UUID("491fb4ce-fa52-4018-964d-43b77c5b13de")
BENCHMARK_SPEC_HASH = (
    "f054e4f42e33ad92b5b42efcd16b28bae1025e24e8cce2e083cce5d18d22bcdb"
)
BENCHMARK_CODE_HASH = (
    "10b8009676314b5d8ed7967b374dc21dfa787c3883fc39dcd508001f1ef1d106"
)

MECHANISM_METRICS = (
    "regime_transitions",
    "short_cycle_count",
    "short_cycle_ratio",
    "round_trip_count",
    "average_holding_duration",
    "turnover",
    "execution_cost",
    "time_invested",
    "average_capital_deployed",
)
ECONOMIC_METRICS = (
    "total_return",
    "cagr",
    "max_drawdown",
    "annualized_volatility",
    "sharpe_ratio",
    "dividend_income",
    "ending_equity",
)
MECHANISM_COMPARISONS = (
    "regime_transitions",
    "short_cycle_ratio",
    "turnover",
    "execution_cost",
)


class ValidationInstrument(DomainModel):
    symbol: Literal["SPY", "QQQ", "IWM"]
    exchange: Literal["ARCX", "XNAS"]


VALIDATION_UNIVERSE = (
    ValidationInstrument(symbol="SPY", exchange="ARCX"),
    ValidationInstrument(symbol="QQQ", exchange="XNAS"),
    ValidationInstrument(symbol="IWM", exchange="ARCX"),
)


class ValidationStrategyRunLock(DomainModel):
    instrument: ValidationInstrument
    role: Literal["SELECTED_VALIDATION", "FIXED_BASELINE_COMPARATOR"]
    confirmation_bars: Literal[1, 2]

    @model_validator(mode="after")
    def validate_role_parameter(self) -> Self:
        expected = 2 if self.role == "SELECTED_VALIDATION" else 1
        if self.confirmation_bars != expected:
            raise ValueError("Validation run role and parameter are inconsistent.")
        return self


class SignalPersistenceValidationProtocol(DomainModel):
    """Deterministic preregistration; it does not authorize execution."""

    protocol_version: Literal[1] = SIGNAL_PERSISTENCE_VALIDATION_PROTOCOL_VERSION
    protocol_id: UUID
    hypothesis_hash: Sha256Hex
    development_protocol_hash: Sha256Hex
    development_evaluation_hash: Sha256Hex
    foundation_binding_hash: Sha256Hex
    validation_snapshot_hash: Sha256Hex
    development_observation_state: Literal[
        "OBSERVED_FOR_SIGNAL_PERSISTENCE_DEVELOPMENT"
    ]
    validation_state: Literal["VALIDATION_RESERVED_UNOPENED"]
    selected_candidate: Literal[2]
    selection_status: Literal["DEVELOPMENT_SELECTED_FOR_POSSIBLE_VALIDATION"]
    selection_provenance: tuple[str, ...] = Field(min_length=1)
    selected_parameter_hash: Sha256Hex
    fixed_baseline_comparator: Literal[1]
    comparator_role: Literal["FIXED_BASELINE_COMPARATOR"]
    comparator_parameter_hash: Sha256Hex
    candidate_3_parameter_hash: Sha256Hex
    candidate_3_status: Literal["NOT_AUTHORIZED_FOR_VALIDATION"]
    universe: tuple[ValidationInstrument, ValidationInstrument, ValidationInstrument]
    validation_range: ProtocolRange
    technical_context_range: ProtocolRange
    strategy_runtime: Literal[
        "simple_trend_filter_persistent_target_percent@1.0.0"
    ]
    strategy_version_id: UUID
    strategy_version_status: Literal["TESTING"]
    strategy_spec_hash: Sha256Hex
    strategy_code_hash: Sha256Hex
    benchmark_runtime: Literal["fully_invested_buy_and_hold@1.0.0"]
    future_strategy_run_matrix: tuple[ValidationStrategyRunLock, ...]
    future_benchmark_instruments: tuple[
        ValidationInstrument, ValidationInstrument, ValidationInstrument
    ]
    independent_capital: Literal["10000 USD per instrument and runtime"]
    fixed_variables: tuple[str, ...] = Field(min_length=1)
    execution_cost_hash: Sha256Hex
    execution_mode: Literal["NEXT_BAR_CLOSE"]
    adjustment: Literal["NONE"]
    corporate_action_accounting: Literal[
        "explicit Corporate Action accounting v1"
    ]
    spy_revision_binding: Literal["SPY 2021-12-17 CASH_DIVIDEND canonical v2"]
    spy_revision_binding_hash: Sha256Hex
    warmup_rules: tuple[str, ...] = Field(min_length=1)
    mechanism_metrics: tuple[str, ...]
    economic_metrics: tuple[str, ...]
    economic_evidence_state: Literal["DESCRIPTIVE_ONLY"]
    whipsaw_definition: Literal["closed cycle exits within <=5 evaluation bars"]
    per_instrument_comparisons: tuple[str, ...]
    per_instrument_rule: Literal[
        "candidate2 <= baseline for all four comparisons; equality allowed"
    ]
    cross_instrument_rule: Literal["at least 2 of 3 instruments supported"]
    validation_decision_states: tuple[
        Literal["MECHANISM_CONFIRMED"], Literal["MECHANISM_NOT_CONFIRMED"]
    ]
    no_economic_override: Literal[True]
    candidate_3_rescue_prohibited: Literal[True]
    anti_tuning_rules: tuple[str, ...] = Field(min_length=1)
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_role: Literal["FUTURE_STRICT_HOLDOUT_CANDIDATE"]
    provider_calls: Literal[0]
    development_runs: Literal[0]
    validation_selected_runs: Literal[0]
    validation_comparator_runs: Literal[0]
    validation_benchmark_runs: Literal[0]
    executable: Literal[False]
    code_provenance: str = Field(min_length=1)
    protocol_hash: Sha256Hex

    @classmethod
    def create(cls, *, code_provenance: str) -> SignalPersistenceValidationProtocol:
        matrix = tuple(
            ValidationStrategyRunLock(
                instrument=instrument,
                role="SELECTED_VALIDATION",
                confirmation_bars=2,
            )
            for instrument in VALIDATION_UNIVERSE
        ) + tuple(
            ValidationStrategyRunLock(
                instrument=instrument,
                role="FIXED_BASELINE_COMPARATOR",
                confirmation_bars=1,
            )
            for instrument in VALIDATION_UNIVERSE
        )
        values: dict[str, object] = {
            "protocol_version": 1,
            "hypothesis_hash": HYPOTHESIS_HASH,
            "development_protocol_hash": DEVELOPMENT_PROTOCOL_HASH,
            "development_evaluation_hash": DEVELOPMENT_EVALUATION_HASH,
            "foundation_binding_hash": FOUNDATION_BINDING_HASH,
            "validation_snapshot_hash": VALIDATION_SNAPSHOT_HASH,
            "development_observation_state": (
                "OBSERVED_FOR_SIGNAL_PERSISTENCE_DEVELOPMENT"
            ),
            "validation_state": "VALIDATION_RESERVED_UNOPENED",
            "selected_candidate": 2,
            "selection_status": "DEVELOPMENT_SELECTED_FOR_POSSIBLE_VALIDATION",
            "selection_provenance": (
                "candidate 2 supported on 3/3 Development instruments",
                "candidate 3 supported on 3/3 Development instruments",
                "the preregistered smaller-change preference selects candidate 2",
                "return and Sharpe cannot override mechanism selection",
            ),
            "selected_parameter_hash": SELECTED_PARAMETER_HASH,
            "fixed_baseline_comparator": 1,
            "comparator_role": "FIXED_BASELINE_COMPARATOR",
            "comparator_parameter_hash": COMPARATOR_PARAMETER_HASH,
            "candidate_3_parameter_hash": CANDIDATE_3_PARAMETER_HASH,
            "candidate_3_status": "NOT_AUTHORIZED_FOR_VALIDATION",
            "universe": VALIDATION_UNIVERSE,
            "validation_range": ProtocolRange(
                start=date(2018, 1, 1), end_exclusive=date(2022, 1, 1)
            ),
            "technical_context_range": ProtocolRange(
                start=date(2017, 12, 1), end_exclusive=date(2018, 1, 1)
            ),
            "strategy_runtime": (
                "simple_trend_filter_persistent_target_percent@1.0.0"
            ),
            "strategy_version_id": STRATEGY_VERSION_ID,
            "strategy_version_status": "TESTING",
            "strategy_spec_hash": STRATEGY_SPEC_HASH,
            "strategy_code_hash": STRATEGY_CODE_HASH,
            "benchmark_runtime": "fully_invested_buy_and_hold@1.0.0",
            "future_strategy_run_matrix": matrix,
            "future_benchmark_instruments": VALIDATION_UNIVERSE,
            "independent_capital": "10000 USD per instrument and runtime",
            "fixed_variables": (
                "sma_period=5",
                "target_percent=1",
                "confirmation_bars=2 selected; 1 fixed comparator only",
                "initial_cash=10000 USD",
                "commission=0.001 proportional",
                "slippage=5 bps adverse",
                "TARGET_PERCENT v1",
                "NEXT_BAR_CLOSE",
                "raw / Adjustment.NONE",
                "Corporate Action accounting v1",
                "long-only; cash-only; no leverage; no short",
            ),
            "execution_cost_hash": EXECUTION_COST_HASH,
            "execution_mode": "NEXT_BAR_CLOSE",
            "adjustment": "NONE",
            "corporate_action_accounting": (
                "explicit Corporate Action accounting v1"
            ),
            "spy_revision_binding": (
                "SPY 2021-12-17 CASH_DIVIDEND canonical v2"
            ),
            "spy_revision_binding_hash": SPY_CANONICAL_V2_HASH,
            "warmup_rules": (
                "2017-12 supplies SMA warmup only",
                "warmup cannot advance confirmation or confirmed regime",
                "warmup cannot create intent, trade, equity, or metrics",
                "evaluation callbacks begin at 2018-01-01",
            ),
            "mechanism_metrics": MECHANISM_METRICS,
            "economic_metrics": ECONOMIC_METRICS,
            "economic_evidence_state": "DESCRIPTIVE_ONLY",
            "whipsaw_definition": (
                "closed cycle exits within <=5 evaluation bars"
            ),
            "per_instrument_comparisons": MECHANISM_COMPARISONS,
            "per_instrument_rule": (
                "candidate2 <= baseline for all four comparisons; equality allowed"
            ),
            "cross_instrument_rule": "at least 2 of 3 instruments supported",
            "validation_decision_states": (
                "MECHANISM_CONFIRMED",
                "MECHANISM_NOT_CONFIRMED",
            ),
            "no_economic_override": True,
            "candidate_3_rescue_prohibited": True,
            "anti_tuning_rules": (
                "no parameter, SMA, cost, target, entry, exit, or window changes",
                "no universe, criterion, benchmark, or date-range changes",
                "candidate 3 cannot rescue candidate 2",
                "Validation confirms a mechanism; it cannot reopen selection",
                "Validation does not approve trading or authorize 2027",
            ),
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_role": "FUTURE_STRICT_HOLDOUT_CANDIDATE",
            "provider_calls": 0,
            "development_runs": 0,
            "validation_selected_runs": 0,
            "validation_comparator_runs": 0,
            "validation_benchmark_runs": 0,
            "executable": False,
            "code_provenance": code_provenance,
        }
        provisional = cls.model_construct(
            **cast(Any, values), protocol_id=UUID(int=0), protocol_hash="0" * 64
        )
        protocol_hash = compute_validation_protocol_hash(provisional)
        return cls.model_validate(
            {
                **values,
                "protocol_id": uuid5(VALIDATION_PROTOCOL_NAMESPACE, protocol_hash),
                "protocol_hash": protocol_hash,
            }
        )

    @model_validator(mode="after")
    def validate_protocol(self) -> Self:
        exact = (
            self.hypothesis_hash == HYPOTHESIS_HASH
            and self.development_protocol_hash == DEVELOPMENT_PROTOCOL_HASH
            and self.development_evaluation_hash == DEVELOPMENT_EVALUATION_HASH
            and self.foundation_binding_hash == FOUNDATION_BINDING_HASH
            and self.validation_snapshot_hash == VALIDATION_SNAPSHOT_HASH
            and self.selected_parameter_hash == SELECTED_PARAMETER_HASH
            and self.comparator_parameter_hash == COMPARATOR_PARAMETER_HASH
            and self.candidate_3_parameter_hash == CANDIDATE_3_PARAMETER_HASH
            and self.execution_cost_hash == EXECUTION_COST_HASH
            and self.spy_revision_binding_hash == SPY_CANONICAL_V2_HASH
            and self.strategy_version_id == STRATEGY_VERSION_ID
            and self.strategy_spec_hash == STRATEGY_SPEC_HASH
            and self.strategy_code_hash == STRATEGY_CODE_HASH
            and self.universe == VALIDATION_UNIVERSE
            and self.future_benchmark_instruments == VALIDATION_UNIVERSE
            and self.mechanism_metrics == MECHANISM_METRICS
            and self.economic_metrics == ECONOMIC_METRICS
            and self.per_instrument_comparisons == MECHANISM_COMPARISONS
        )
        expected_matrix = tuple(
            (role, instrument.symbol, instrument.exchange, confirmation)
            for role, confirmation in (
                ("SELECTED_VALIDATION", 2),
                ("FIXED_BASELINE_COMPARATOR", 1),
            )
            for instrument in VALIDATION_UNIVERSE
        )
        actual_matrix = tuple(
            (
                item.role,
                item.instrument.symbol,
                item.instrument.exchange,
                item.confirmation_bars,
            )
            for item in self.future_strategy_run_matrix
        )
        if not exact or actual_matrix != expected_matrix:
            raise ValueError("Validation protocol frozen identity changed.")
        expected_hash = compute_validation_protocol_hash(self)
        if self.protocol_hash != expected_hash:
            raise ValueError("Validation protocol hash is inconsistent.")
        if self.protocol_id != uuid5(VALIDATION_PROTOCOL_NAMESPACE, expected_hash):
            raise ValueError("Validation protocol ID is inconsistent.")
        return self


def validation_protocol_document(
    protocol: SignalPersistenceValidationProtocol,
) -> dict[str, object]:
    return protocol.model_dump(mode="json", exclude={"protocol_id", "protocol_hash"})


def compute_validation_protocol_hash(
    protocol: SignalPersistenceValidationProtocol,
) -> str:
    return _sha256(validation_protocol_document(protocol))


class ValidationProtocolSeal(DomainModel):
    seal_version: Literal[1] = VALIDATION_SEAL_VERSION
    sealed_at: UtcDateTime
    protocol_hash: Sha256Hex
    development_evaluation_hash: Sha256Hex
    validation_snapshot_hash: Sha256Hex
    validation_state: Literal["VALIDATION_RESERVED_UNOPENED"]
    protocol_state: Literal["VALIDATION_PROTOCOL_SEALED"]
    ordering_guarantee: Literal["SEALED_BEFORE_FIRST_VALIDATION_STRATEGY_BAR"]
    first_validation_strategy_bar_consumed: Literal[False]
    execution_authorization_created: Literal[False]
    seal_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        protocol: SignalPersistenceValidationProtocol,
        *,
        sealed_at: datetime,
    ) -> ValidationProtocolSeal:
        values: dict[str, object] = {
            "seal_version": 1,
            "sealed_at": sealed_at,
            "protocol_hash": protocol.protocol_hash,
            "development_evaluation_hash": protocol.development_evaluation_hash,
            "validation_snapshot_hash": protocol.validation_snapshot_hash,
            "validation_state": "VALIDATION_RESERVED_UNOPENED",
            "protocol_state": "VALIDATION_PROTOCOL_SEALED",
            "ordering_guarantee": (
                "SEALED_BEFORE_FIRST_VALIDATION_STRATEGY_BAR"
            ),
            "first_validation_strategy_bar_consumed": False,
            "execution_authorization_created": False,
        }
        provisional = cls.model_construct(**cast(Any, values), seal_hash="0" * 64)
        return cls.model_validate(
            {**values, "seal_hash": compute_validation_seal_hash(provisional)}
        )

    @model_validator(mode="after")
    def validate_seal(self) -> Self:
        if self.seal_hash != compute_validation_seal_hash(self):
            raise ValueError("Validation seal hash is inconsistent.")
        return self


def compute_validation_seal_hash(seal: ValidationProtocolSeal) -> str:
    return _sha256(seal.model_dump(mode="json", exclude={"seal_hash"}))


class ValidationExecutionAuthorization(DomainModel):
    """Exact one-purpose authorization created before Validation observation."""

    authorization_id: UUID
    authorization_version: Literal[1] = VALIDATION_EXECUTION_AUTHORIZATION_VERSION
    created_at: UtcDateTime
    hypothesis_hash: Sha256Hex
    development_evaluation_hash: Sha256Hex
    validation_protocol_hash: Sha256Hex
    validation_seal_hash: Sha256Hex
    validation_snapshot_hash: Sha256Hex
    strategy_version_id: UUID
    strategy_spec_hash: Sha256Hex
    strategy_code_hash: Sha256Hex
    benchmark_version_id: UUID
    benchmark_spec_hash: Sha256Hex
    benchmark_code_hash: Sha256Hex
    selected_parameter_hash: Sha256Hex
    comparator_parameter_hash: Sha256Hex
    allowed_universe: tuple[
        ValidationInstrument, ValidationInstrument, ValidationInstrument
    ]
    evaluation_range: ProtocolRange
    selected_run_matrix: tuple[
        ValidationStrategyRunLock,
        ValidationStrategyRunLock,
        ValidationStrategyRunLock,
    ]
    comparator_run_matrix: tuple[
        ValidationStrategyRunLock,
        ValidationStrategyRunLock,
        ValidationStrategyRunLock,
    ]
    benchmark_run_matrix: tuple[
        ValidationInstrument, ValidationInstrument, ValidationInstrument
    ]
    candidate_3_status: Literal["NOT_AUTHORIZED_FOR_VALIDATION"]
    provider_access: Literal["PROHIBITED"]
    year_2027_access: Literal["PROHIBITED"]
    purpose: Literal["SIGNAL_PERSISTENCE_VALIDATION_EXECUTION"]
    code_provenance: str = Field(min_length=1)
    authorization_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        protocol: SignalPersistenceValidationProtocol,
        seal: ValidationProtocolSeal,
        *,
        created_at: datetime,
        code_provenance: str,
    ) -> ValidationExecutionAuthorization:
        if created_at < seal.sealed_at:
            raise ValueError("Validation authorization cannot predate the seal.")
        selected = tuple(
            item
            for item in protocol.future_strategy_run_matrix
            if item.role == "SELECTED_VALIDATION"
        )
        comparator = tuple(
            item
            for item in protocol.future_strategy_run_matrix
            if item.role == "FIXED_BASELINE_COMPARATOR"
        )
        values: dict[str, object] = {
            "authorization_id": uuid4(),
            "authorization_version": VALIDATION_EXECUTION_AUTHORIZATION_VERSION,
            "created_at": created_at,
            "hypothesis_hash": protocol.hypothesis_hash,
            "development_evaluation_hash": protocol.development_evaluation_hash,
            "validation_protocol_hash": protocol.protocol_hash,
            "validation_seal_hash": seal.seal_hash,
            "validation_snapshot_hash": protocol.validation_snapshot_hash,
            "strategy_version_id": protocol.strategy_version_id,
            "strategy_spec_hash": protocol.strategy_spec_hash,
            "strategy_code_hash": protocol.strategy_code_hash,
            "benchmark_version_id": BENCHMARK_VERSION_ID,
            "benchmark_spec_hash": BENCHMARK_SPEC_HASH,
            "benchmark_code_hash": BENCHMARK_CODE_HASH,
            "selected_parameter_hash": protocol.selected_parameter_hash,
            "comparator_parameter_hash": protocol.comparator_parameter_hash,
            "allowed_universe": protocol.universe,
            "evaluation_range": protocol.validation_range,
            "selected_run_matrix": selected,
            "comparator_run_matrix": comparator,
            "benchmark_run_matrix": protocol.future_benchmark_instruments,
            "candidate_3_status": protocol.candidate_3_status,
            "provider_access": "PROHIBITED",
            "year_2027_access": "PROHIBITED",
            "purpose": "SIGNAL_PERSISTENCE_VALIDATION_EXECUTION",
            "code_provenance": code_provenance,
        }
        provisional = cls.model_construct(
            **cast(Any, values), authorization_hash="0" * 64
        )
        return cls.model_validate(
            {
                **values,
                "authorization_hash": compute_validation_authorization_hash(
                    provisional
                ),
            }
        )

    @model_validator(mode="after")
    def validate_authorization(self) -> Self:
        if (
            self.hypothesis_hash != HYPOTHESIS_HASH
            or self.development_evaluation_hash != DEVELOPMENT_EVALUATION_HASH
            or self.validation_snapshot_hash != VALIDATION_SNAPSHOT_HASH
            or self.strategy_version_id != STRATEGY_VERSION_ID
            or self.strategy_spec_hash != STRATEGY_SPEC_HASH
            or self.strategy_code_hash != STRATEGY_CODE_HASH
            or self.benchmark_version_id != BENCHMARK_VERSION_ID
            or self.benchmark_spec_hash != BENCHMARK_SPEC_HASH
            or self.benchmark_code_hash != BENCHMARK_CODE_HASH
            or self.selected_parameter_hash != SELECTED_PARAMETER_HASH
            or self.comparator_parameter_hash != COMPARATOR_PARAMETER_HASH
            or self.allowed_universe != VALIDATION_UNIVERSE
            or self.benchmark_run_matrix != VALIDATION_UNIVERSE
            or tuple(item.confirmation_bars for item in self.selected_run_matrix)
            != (2, 2, 2)
            or tuple(item.confirmation_bars for item in self.comparator_run_matrix)
            != (1, 1, 1)
        ):
            raise ValueError("Validation authorization scope changed.")
        if self.authorization_hash != compute_validation_authorization_hash(self):
            raise ValueError("Validation authorization hash is inconsistent.")
        return self


def compute_validation_authorization_hash(
    authorization: ValidationExecutionAuthorization,
) -> str:
    return _sha256(
        authorization.model_dump(
            mode="json",
            exclude={"authorization_id", "created_at", "authorization_hash"},
        )
    )


class SignalPersistenceValidationAccessGuard:
    """Require exact protocol, seal, authorization, Snapshot, and range identities."""

    @staticmethod
    def _require_frozen_authority(
        *,
        protocol: SignalPersistenceValidationProtocol,
        seal: ValidationProtocolSeal,
        authorization: ValidationExecutionAuthorization,
    ) -> None:
        if (
            protocol.protocol_hash != compute_validation_protocol_hash(protocol)
            or seal.seal_hash != compute_validation_seal_hash(seal)
            or authorization.authorization_hash
            != compute_validation_authorization_hash(authorization)
            or authorization.validation_protocol_hash != protocol.protocol_hash
            or authorization.validation_seal_hash != seal.seal_hash
            or authorization.validation_snapshot_hash
            != protocol.validation_snapshot_hash
            or authorization.hypothesis_hash != protocol.hypothesis_hash
            or authorization.development_evaluation_hash
            != protocol.development_evaluation_hash
            or authorization.strategy_version_id != STRATEGY_VERSION_ID
            or authorization.strategy_spec_hash != STRATEGY_SPEC_HASH
            or authorization.strategy_code_hash != STRATEGY_CODE_HASH
            or authorization.benchmark_version_id != BENCHMARK_VERSION_ID
            or authorization.benchmark_spec_hash != BENCHMARK_SPEC_HASH
            or authorization.benchmark_code_hash != BENCHMARK_CODE_HASH
            or authorization.selected_parameter_hash
            != protocol.selected_parameter_hash
            or authorization.comparator_parameter_hash
            != protocol.comparator_parameter_hash
            or authorization.candidate_3_status != protocol.candidate_3_status
            or authorization.allowed_universe != protocol.universe
            or authorization.evaluation_range != protocol.validation_range
            or authorization.provider_access != "PROHIBITED"
            or authorization.year_2027_access != "PROHIBITED"
            or authorization.purpose
            != "SIGNAL_PERSISTENCE_VALIDATION_EXECUTION"
            or authorization.created_at < seal.sealed_at
        ):
            raise ResearchProtocolError(
                "Validation execution authorization identity differs."
            )

    @staticmethod
    def require_validation_access(
        *,
        protocol: SignalPersistenceValidationProtocol,
        seal: ValidationProtocolSeal | None,
        authorization: ValidationExecutionAuthorization | None,
        snapshot_hash: str,
        range_: ProtocolRange,
        confirmation_bars: int,
        role: str,
        instrument: ValidationInstrument,
        access_source: str,
    ) -> None:
        if confirmation_bars == 3:
            raise ResearchProtocolError(
                "Candidate 3 is not authorized for Validation rescue."
            )
        if confirmation_bars not in (2, 1):
            raise ResearchProtocolError("Validation parameter is not authorized.")
        expected_role = (
            "SELECTED_VALIDATION"
            if confirmation_bars == 2
            else "FIXED_BASELINE_COMPARATOR"
        )
        if role != expected_role:
            raise ResearchProtocolError(
                "Validation parameter is not authorized for the requested role."
            )
        if access_source != "SNAPSHOT_ONLY":
            raise ResearchProtocolError("Provider access is prohibited in Validation.")
        if seal is None:
            raise ResearchProtocolError("Validation access requires a protocol seal.")
        if authorization is None:
            raise ResearchProtocolError(
                "Validation access requires exact execution authorization."
            )
        exact_range = ProtocolRange(
            start=date(2018, 1, 1), end_exclusive=date(2022, 1, 1)
        )
        if range_ != exact_range:
            raise ResearchProtocolError("Validation range identity differs.")
        if instrument not in protocol.universe:
            raise ResearchProtocolError("Validation universe identity differs.")
        if snapshot_hash != protocol.validation_snapshot_hash:
            raise ResearchProtocolError("Validation Snapshot identity differs.")
        if (
            seal.protocol_hash != protocol.protocol_hash
            or seal.validation_snapshot_hash != protocol.validation_snapshot_hash
            or seal.protocol_state != "VALIDATION_PROTOCOL_SEALED"
            or seal.first_validation_strategy_bar_consumed
        ):
            raise ResearchProtocolError("Validation seal identity differs.")
        SignalPersistenceValidationAccessGuard._require_frozen_authority(
            protocol=protocol, seal=seal, authorization=authorization
        )
        matrix = (
            authorization.selected_run_matrix
            if role == "SELECTED_VALIDATION"
            else authorization.comparator_run_matrix
        )
        if not any(
            item.instrument == instrument
            and item.confirmation_bars == confirmation_bars
            for item in matrix
        ):
            raise ResearchProtocolError("Validation run matrix identity differs.")

    @staticmethod
    def require_benchmark_access(
        *,
        protocol: SignalPersistenceValidationProtocol,
        seal: ValidationProtocolSeal,
        authorization: ValidationExecutionAuthorization,
        snapshot_hash: str,
        range_: ProtocolRange,
        instrument: ValidationInstrument,
        access_source: str,
    ) -> None:
        if access_source != "SNAPSHOT_ONLY":
            raise ResearchProtocolError("Provider access is prohibited in Validation.")
        SignalPersistenceValidationAccessGuard._require_frozen_authority(
            protocol=protocol, seal=seal, authorization=authorization
        )
        if (
            range_ != protocol.validation_range
            or snapshot_hash != protocol.validation_snapshot_hash
            or seal.protocol_hash != protocol.protocol_hash
            or instrument not in authorization.benchmark_run_matrix
        ):
            raise ResearchProtocolError("Validation Benchmark authorization differs.")


class ValidationMechanismFacts(DomainModel):
    regime_transitions: int = Field(ge=0)
    short_cycle_ratio: NonNegativeDecimal
    turnover: NonNegativeDecimal
    execution_cost: NonNegativeDecimal


def instrument_mechanism_supported(
    *, selected: ValidationMechanismFacts, baseline: ValidationMechanismFacts
) -> bool:
    return all(
        (
            selected.regime_transitions <= baseline.regime_transitions,
            selected.short_cycle_ratio <= baseline.short_cycle_ratio,
            selected.turnover <= baseline.turnover,
            selected.execution_cost <= baseline.execution_cost,
        )
    )


def validation_mechanism_decision(
    instrument_support: tuple[bool, bool, bool],
) -> Literal["MECHANISM_CONFIRMED", "MECHANISM_NOT_CONFIRMED"]:
    return (
        "MECHANISM_CONFIRMED"
        if sum(instrument_support) >= 2
        else "MECHANISM_NOT_CONFIRMED"
    )


def _sha256(document: object) -> str:
    return hashlib.sha256(canonical_json_bytes(document)).hexdigest()
