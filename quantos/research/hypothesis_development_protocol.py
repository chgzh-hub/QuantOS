"""Immutable M1-18 signal-persistence Development protocol."""

from __future__ import annotations

import hashlib
from datetime import date
from typing import TYPE_CHECKING, Literal, Self
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.core.types import NonEmptyStr
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.exceptions import ResearchProtocolError

if TYPE_CHECKING:
    from quantos.research.signal_persistence_validation_models import (
        SignalPersistenceValidationProtocol,
        ValidationExecutionAuthorization,
        ValidationInstrument,
        ValidationProtocolSeal,
    )

HYPOTHESIS_DEVELOPMENT_PROTOCOL_VERSION: Literal[1] = 1
PROTOCOL_NAMESPACE = UUID("85a1b4e8-fcbc-48b0-b477-cb67ea82ae9a")
SIGNAL_PERSISTENCE_HYPOTHESIS_HASH = (
    "d8bdae09453636f7db2a84232dd44e3fb6406b29ed0983dc1562493e36814b90"
)
M1_16_LEDGER_HASH = "5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb"
M1_17_FOUNDATION_HASH = (
    "1164e98a0f4caea70ad3994999a82e968bbe2edd909a05ba74daba5df7f892d3"
)
DEVELOPMENT_SNAPSHOT_HASH = (
    "9d6fb8c1a13b7e4c8785ec3da1e75d2ec6d35dddf676020a3d2a7fcf6dba0f60"
)
VALIDATION_SNAPSHOT_HASH = (
    "1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6"
)
EXECUTION_COST_HASH = "62610d477ccd0d90910d7a69837a8f4c1257a252685900814f417d9e7a8cd133"
CONFIRMATION_CANDIDATES = (1, 2, 3)
PRIMARY_METRICS = (
    "regime_transitions",
    "short_cycle_count",
    "short_cycle_ratio",
    "round_trips",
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
)


class ProtocolRange(DomainModel):
    start: date
    end_exclusive: date

    @model_validator(mode="after")
    def validate_range(self) -> Self:
        if self.end_exclusive <= self.start:
            raise ValueError("Protocol range must be positive and end-exclusive.")
        return self


class CandidateParameterLock(DomainModel):
    confirmation_bars: Literal[1, 2, 3]
    parameter_hash: Sha256Hex

    @classmethod
    def create(cls, confirmation_bars: Literal[1, 2, 3]) -> CandidateParameterLock:
        return cls(
            confirmation_bars=confirmation_bars,
            parameter_hash=_parameter_hash(confirmation_bars),
        )

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        expected = _parameter_hash(self.confirmation_bars)
        if self.parameter_hash != expected:
            raise ValueError("Candidate parameter hash is inconsistent.")
        return self


class HypothesisDevelopmentProtocol(DomainModel):
    """A deterministic freeze artifact; it does not authorize execution."""

    protocol_version: Literal[1] = HYPOTHESIS_DEVELOPMENT_PROTOCOL_VERSION
    protocol_id: UUID
    hypothesis_hash: Sha256Hex
    ledger_hash: Sha256Hex
    foundation_hash: Sha256Hex
    development_snapshot_hash: Sha256Hex
    validation_snapshot_hash: Sha256Hex
    validation_state: Literal["VALIDATION_RESERVED_UNOPENED"]
    development_state: Literal["DEVELOPMENT_RESERVED"]
    universe: tuple[Literal["SPY", "QQQ", "IWM"], ...]
    development_range: ProtocolRange
    technical_context_range: ProtocolRange
    candidates: tuple[CandidateParameterLock, ...]
    baseline_runtime: Literal["simple_trend_filter_target_percent@1.0.0"]
    candidate_runtime: Literal["simple_trend_filter_persistent_target_percent@1.0.0"]
    fixed_variables: tuple[NonEmptyStr, ...] = Field(min_length=1)
    primary_metrics: tuple[NonEmptyStr, ...]
    economic_metrics: tuple[NonEmptyStr, ...]
    selection_rules: tuple[NonEmptyStr, ...] = Field(min_length=1)
    anti_leakage_rules: tuple[NonEmptyStr, ...] = Field(min_length=1)
    code_provenance: NonEmptyStr
    executable: Literal[False] = False
    protocol_hash: Sha256Hex

    @classmethod
    def create(cls, *, code_provenance: str) -> HypothesisDevelopmentProtocol:
        values: dict[str, object] = {
            "protocol_version": 1,
            "hypothesis_hash": SIGNAL_PERSISTENCE_HYPOTHESIS_HASH,
            "ledger_hash": M1_16_LEDGER_HASH,
            "foundation_hash": M1_17_FOUNDATION_HASH,
            "development_snapshot_hash": DEVELOPMENT_SNAPSHOT_HASH,
            "validation_snapshot_hash": VALIDATION_SNAPSHOT_HASH,
            "validation_state": "VALIDATION_RESERVED_UNOPENED",
            "development_state": "DEVELOPMENT_RESERVED",
            "universe": ("SPY", "QQQ", "IWM"),
            "development_range": ProtocolRange(
                start=date(2010, 1, 1), end_exclusive=date(2018, 1, 1)
            ),
            "technical_context_range": ProtocolRange(
                start=date(2009, 12, 1), end_exclusive=date(2010, 1, 1)
            ),
            "candidates": (
                CandidateParameterLock.create(1),
                CandidateParameterLock.create(2),
                CandidateParameterLock.create(3),
            ),
            "baseline_runtime": "simple_trend_filter_target_percent@1.0.0",
            "candidate_runtime": (
                "simple_trend_filter_persistent_target_percent@1.0.0"
            ),
            "fixed_variables": (
                "sma_period=5",
                "target_percent=1",
                "initial_cash=10000 USD per independent run",
                "commission=0.001 proportional",
                "slippage=5 bps adverse",
                "NEXT_BAR_CLOSE",
                "TARGET_PERCENT semantics v1",
                "raw/NONE prices",
                "explicit Corporate Action accounting v1 from bound snapshot",
                "benchmark=fully_invested_buy_and_hold@1.0.0",
            ),
            "primary_metrics": PRIMARY_METRICS,
            "economic_metrics": ECONOMIC_METRICS,
            "selection_rules": (
                "candidate must not increase transitions, short-cycle ratio, "
                "turnover, or cost",
                "report every instrument separately; aggregate cannot hide failure",
                "direction must hold on at least two of three instruments",
                "no obvious turnover or whipsaw explosion on any instrument",
                "if candidates 2 and 3 both qualify, prefer 2",
                "return or Sharpe cannot override mechanism failure",
                "select at most one candidate for later Validation",
            ),
            "anti_leakage_rules": (
                "Validation snapshot and [2018-01-01,2022-01-01) are inaccessible",
                "2027 remains NOT_FETCHED / NOT_OBSERVED",
                "no provider call, real backtest, metric, or snapshot creation",
                "do not inspect Development or Validation performance during freeze",
            ),
            "code_provenance": code_provenance,
            "executable": False,
        }
        protocol_hash = _hash(values)
        return cls.model_validate(
            {
                **values,
                "protocol_id": uuid5(PROTOCOL_NAMESPACE, protocol_hash),
                "protocol_hash": protocol_hash,
            }
        )

    @model_validator(mode="after")
    def validate_protocol(self) -> Self:
        if tuple(item.confirmation_bars for item in self.candidates) != (1, 2, 3):
            raise ValueError("Confirmation candidates must be exactly {1,2,3}.")
        if self.primary_metrics != PRIMARY_METRICS:
            raise ValueError("Primary mechanism metrics changed.")
        if self.economic_metrics != ECONOMIC_METRICS:
            raise ValueError("Economic metrics changed.")
        expected = compute_protocol_hash(self)
        if self.protocol_hash != expected:
            raise ValueError("Development protocol hash is inconsistent.")
        if self.protocol_id != uuid5(PROTOCOL_NAMESPACE, expected):
            raise ValueError("Development protocol ID is inconsistent.")
        return self


class ValidationAccessGuard:
    """Fail closed before ordinary Development code can open Validation data."""

    @staticmethod
    def require_development_access(
        *, snapshot_hash: str, range_: ProtocolRange
    ) -> None:
        overlaps_validation = range_.start < date(
            2022, 1, 1
        ) and range_.end_exclusive > date(2018, 1, 1)
        if snapshot_hash == VALIDATION_SNAPSHOT_HASH or overlaps_validation:
            raise ResearchProtocolError("Validation data is reserved and unopened.")
        if snapshot_hash != DEVELOPMENT_SNAPSHOT_HASH:
            raise ResearchProtocolError(
                "Development snapshot identity is not authorized."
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
        """Delegate to the exact-identity M1-20 guard without a bypass flag."""
        from quantos.research.signal_persistence_validation_models import (
            SignalPersistenceValidationAccessGuard,
        )

        SignalPersistenceValidationAccessGuard.require_validation_access(
            protocol=protocol,
            seal=seal,
            authorization=authorization,
            snapshot_hash=snapshot_hash,
            range_=range_,
            confirmation_bars=confirmation_bars,
            role=role,
            instrument=instrument,
            access_source=access_source,
        )


def protocol_document(protocol: HypothesisDevelopmentProtocol) -> dict[str, object]:
    return protocol.model_dump(mode="json", exclude={"protocol_id", "protocol_hash"})


def compute_protocol_hash(protocol: HypothesisDevelopmentProtocol) -> str:
    return _hash(protocol_document(protocol))


def _json_value(value: object) -> object:
    if isinstance(value, DomainModel):
        return value.model_dump(mode="json")
    if isinstance(value, tuple):
        return [_json_value(item) for item in value]
    return value


def _hash(document: dict[str, object]) -> str:
    payload = {key: _json_value(value) for key, value in document.items()}
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


def _parameter_hash(confirmation_bars: int) -> str:
    return hashlib.sha256(
        canonical_json_bytes(
            {
                "confirmation_bars": confirmation_bars,
                "sma_period": 5,
                "target_percent": "1",
            }
        )
    ).hexdigest()
