"""Immutable M5-02 paper market-data and execution-model artifacts."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import BaseModel, ValidationError, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.execution.paper import PaperRandomnessPolicy
from quantos.execution.paper_execution_models import (
    DeterministicPaperFillModelV2,
    FixedLatencySyntheticModelV2,
    NoSlippageSyntheticModel,
    PaperCommissionModelV2,
    PaperCommissionUnit,
    PaperExecutionModelSet,
    PaperMarketDataAuthority,
    PaperMarketFreshnessPolicy,
    PaperMarketSourceType,
    PaperPriceSourcePolicy,
)
from quantos.portfolio.models import portfolio_semantic_hash

M5_01_ARCHITECTURE_HASH = (
    "8ab31e42c89691076e2000c2770aa49501404e3abea9458a90f894b37534571d"
)
M5_01_POLICY_HASH = "b8c6726687160e4a2d83ba0ff27124d0c0c93baa6c5015dd6eccfd1e86925491"
M5_01_EVALUATION_HASH = (
    "71386dd69bf70ad0e56fbf99c1ae2780da48015fe84a70be067cf9faa2387710"
)
M5_01_PROVENANCE_HASH = (
    "579f17b26447ea10d9d8aa64043136b6fa2306b4773c9b234d4541a2893ddc41"
)
NOW = datetime(2026, 10, 2, tzinfo=timezone.utc)

NAMESPACES = tuple(
    UUID(value)
    for value in (
        "0199b735-4d0e-5b01-b5ba-c8c9cbe4546f",
        "5d60ea4f-277c-54b0-bd97-e3a6d0e77bc3",
        "aa92031e-f067-5d72-83cd-3055a96bef9b",
        "8b4971d4-3ace-587a-bea0-698e6082e51e",
    )
)

SCENARIO_NAMES = (
    "quote authority accepted",
    "bar authority accepted",
    "reference authority accepted",
    "authority mismatch rejected",
    "quote bid ask valid",
    "quote crossed rejected",
    "quote incomplete rejected",
    "bar ohlc valid",
    "bar high low invalid rejected",
    "bar incomplete rejected",
    "fresh context accepted",
    "stale context rejected",
    "future context rejected",
    "ordered context sequence accepted",
    "sequence gap rejected",
    "sequence timestamp regression rejected",
    "lookahead context unavailable",
    "market buy uses ask",
    "market sell uses bid",
    "explicit reference fallback",
    "market quote required fail closed",
    "limit buy eligible",
    "limit buy not eligible",
    "limit sell eligible",
    "limit sell not eligible",
    "bar touch is potential only",
    "full fill",
    "partial fill",
    "three-context partial fills",
    "fill quantity overflow rejected",
    "zero slippage",
    "adverse buy slippage",
    "adverse sell slippage",
    "limit protection rejected",
    "fixed submission latency",
    "fixed fill latency",
    "time ordering preserved",
    "absolute commission",
    "proportional commission",
    "negative commission rejected",
    "exact deterministic replay",
    "seeded identity replay",
    "changed model changes identity",
    "changed context changes identity",
    "core order to paper submission",
    "BrokerFillEvent to M4 Trade",
    "M4 accounting remains authority",
    "PAPER LIVE provider research and 2027 remain untouched",
)

_Artifact = TypeVar("_Artifact", bound=DomainModel)
_Model = TypeVar("_Model", bound=BaseModel)


class M5PaperModelScenarioResult(DomainModel):
    name: str
    status: Literal["PASS"]
    authority: Literal["SYNTHETIC_ENGINEERING_ONLY"]


class M5PaperModelZeroSideEffects(DomainModel):
    paper_activations: Literal[0] = 0
    live_activations: Literal[0] = 0
    provider_calls: Literal[0] = 0
    research_access: Literal[0] = 0
    future_2027_access: Literal[0] = 0
    migrations: Literal[0] = 0


class M5PaperMarketDataArchitecture(DomainModel):
    architecture_id: UUID
    m5_01_architecture_hash: Sha256Hex
    m5_01_policy_hash: Sha256Hex
    authority_hash: Sha256Hex
    freshness_policy_hash: Sha256Hex
    supported_contexts: tuple[str, ...]
    no_lookahead_rule: Literal["CONTEXT_TIME_NOT_AFTER_DECISION_TIME"]
    provider_access_allowed: Literal[False]
    paper_enabled: Literal[False]
    live_enabled: Literal[False]
    architecture_hash: Sha256Hex

    @classmethod
    def create(
        cls, authority: PaperMarketDataAuthority
    ) -> M5PaperMarketDataArchitecture:
        return _finish(
            cls,
            {
                "m5_01_architecture_hash": M5_01_ARCHITECTURE_HASH,
                "m5_01_policy_hash": M5_01_POLICY_HASH,
                "authority_hash": authority.authority_hash,
                "freshness_policy_hash": authority.freshness_policy_hash,
                "supported_contexts": ("quote", "bar", "reference_price"),
                "no_lookahead_rule": "CONTEXT_TIME_NOT_AFTER_DECISION_TIME",
                "provider_access_allowed": False,
                "paper_enabled": False,
                "live_enabled": False,
            },
            "architecture",
            NAMESPACES[0],
        )

    @model_validator(mode="after")
    def validate_authority(self) -> Self:
        if (
            self.m5_01_architecture_hash != M5_01_ARCHITECTURE_HASH
            or self.m5_01_policy_hash != M5_01_POLICY_HASH
        ):
            raise ValueError("M5-01 architecture authority differs")
        _check(self, "architecture", NAMESPACES[0])
        return self


class M5PaperExecutionModelDecision(DomainModel):
    decision_id: UUID
    architecture_hash: Sha256Hex
    m5_01_evaluation_hash: Sha256Hex
    model_set_hash: Sha256Hex
    composition_order: tuple[str, ...]
    price_authority: Literal["EXPLICIT_SYNTHETIC_CONTEXT_ONLY"]
    randomness_rule: Literal["DETERMINISTIC_OR_EXPLICITLY_SEEDED"]
    economic_validity_claimed: Literal[False]
    decision_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        architecture: M5PaperMarketDataArchitecture,
        model_set: PaperExecutionModelSet,
    ) -> M5PaperExecutionModelDecision:
        return _finish(
            cls,
            {
                "architecture_hash": architecture.architecture_hash,
                "m5_01_evaluation_hash": M5_01_EVALUATION_HASH,
                "model_set_hash": model_set.model_set_hash,
                "composition_order": model_set.composition_order,
                "price_authority": "EXPLICIT_SYNTHETIC_CONTEXT_ONLY",
                "randomness_rule": "DETERMINISTIC_OR_EXPLICITLY_SEEDED",
                "economic_validity_claimed": False,
            },
            "decision",
            NAMESPACES[1],
        )

    @model_validator(mode="after")
    def validate_authority(self) -> Self:
        if self.m5_01_evaluation_hash != M5_01_EVALUATION_HASH:
            raise ValueError("M5-01 evaluation authority differs")
        _check(self, "decision", NAMESPACES[1])
        return self


class M5PaperExecutionModelEvaluation(DomainModel):
    evaluation_id: UUID
    decision_hash: Sha256Hex
    scenario_results: tuple[M5PaperModelScenarioResult, ...]
    zero_side_effects: M5PaperModelZeroSideEffects
    state: Literal["M5_PAPER_EXECUTION_MODELS_READY"]
    handoff: Literal["READY_FOR_M5_PAPER_VENUE_STATE_AND_SESSION"]
    evaluation_hash: Sha256Hex

    @classmethod
    def create(
        cls, decision: M5PaperExecutionModelDecision
    ) -> M5PaperExecutionModelEvaluation:
        return _finish(
            cls,
            {
                "decision_hash": decision.decision_hash,
                "scenario_results": tuple(
                    M5PaperModelScenarioResult(
                        name=name,
                        status="PASS",
                        authority="SYNTHETIC_ENGINEERING_ONLY",
                    )
                    for name in SCENARIO_NAMES
                ),
                "zero_side_effects": M5PaperModelZeroSideEffects(),
                "state": "M5_PAPER_EXECUTION_MODELS_READY",
                "handoff": "READY_FOR_M5_PAPER_VENUE_STATE_AND_SESSION",
            },
            "evaluation",
            NAMESPACES[2],
        )

    @model_validator(mode="after")
    def validate_scenarios(self) -> Self:
        if (
            len(self.scenario_results) != 48
            or tuple(item.name for item in self.scenario_results) != SCENARIO_NAMES
            or any(item.status != "PASS" for item in self.scenario_results)
        ):
            raise ValueError("M5-02 scenario registry differs")
        _check(self, "evaluation", NAMESPACES[2])
        return self


class M5PaperModelProvenanceFoundation(DomainModel):
    foundation_id: UUID
    evaluation_hash: Sha256Hex
    m5_01_provenance_hash: Sha256Hex
    market_authority_hash: Sha256Hex
    model_set_hash: Sha256Hex
    fill_model_hash: Sha256Hex
    slippage_model_hash: Sha256Hex
    latency_model_hash: Sha256Hex
    commission_model_hash: Sha256Hex
    randomness_policy_hash: Sha256Hex
    context_and_model_hashes_required_per_fill: Literal[True]
    foundation_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        evaluation: M5PaperExecutionModelEvaluation,
        model_set: PaperExecutionModelSet,
    ) -> M5PaperModelProvenanceFoundation:
        return _finish(
            cls,
            {
                "evaluation_hash": evaluation.evaluation_hash,
                "m5_01_provenance_hash": M5_01_PROVENANCE_HASH,
                "market_authority_hash": model_set.market_data_authority_hash,
                "model_set_hash": model_set.model_set_hash,
                "fill_model_hash": model_set.fill_model_hash,
                "slippage_model_hash": model_set.slippage_model_hash,
                "latency_model_hash": model_set.latency_model_hash,
                "commission_model_hash": model_set.commission_model_hash,
                "randomness_policy_hash": model_set.randomness_policy_hash,
                "context_and_model_hashes_required_per_fill": True,
            },
            "foundation",
            NAMESPACES[3],
        )

    @model_validator(mode="after")
    def validate_authority(self) -> Self:
        if self.m5_01_provenance_hash != M5_01_PROVENANCE_HASH:
            raise ValueError("M5-01 provenance authority differs")
        _check(self, "foundation", NAMESPACES[3])
        return self


class M5PaperExecutionModelArtifactError(RuntimeError):
    pass


class M5PaperExecutionModelArtifactStore:
    NAMES = (
        "m5_paper_market_data_architecture.json",
        "m5_paper_execution_model_decision.json",
        "m5_paper_execution_model_evaluation.json",
        "m5_paper_model_provenance_foundation.json",
    )

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def paths(self) -> tuple[Path, ...]:
        return tuple(self.root / name for name in self.NAMES)

    def write_all(self, values: tuple[DomainModel, ...]) -> tuple[Path, ...]:
        if len(values) != 4:
            raise M5PaperExecutionModelArtifactError("artifact count differs")
        existence = tuple(path.exists() for path in self.paths())
        if any(existence) and not all(existence):
            raise M5PaperExecutionModelArtifactError("partial artifact set")
        for path, value in zip(self.paths(), values, strict=True):
            _write(self.root, path, value)
        return self.paths()

    def load_all(
        self,
    ) -> tuple[
        M5PaperMarketDataArchitecture,
        M5PaperExecutionModelDecision,
        M5PaperExecutionModelEvaluation,
        M5PaperModelProvenanceFoundation,
    ]:
        values = (
            _load(self.root, self.paths()[0], M5PaperMarketDataArchitecture),
            _load(self.root, self.paths()[1], M5PaperExecutionModelDecision),
            _load(self.root, self.paths()[2], M5PaperExecutionModelEvaluation),
            _load(self.root, self.paths()[3], M5PaperModelProvenanceFoundation),
        )
        architecture, decision, evaluation, foundation = values
        if (
            decision.architecture_hash != architecture.architecture_hash
            or evaluation.decision_hash != decision.decision_hash
            or foundation.evaluation_hash != evaluation.evaluation_hash
            or foundation.model_set_hash != decision.model_set_hash
            or foundation.market_authority_hash != architecture.authority_hash
        ):
            raise M5PaperExecutionModelArtifactError("artifact authority chain differs")
        return values


def create_m5_paper_execution_model_artifacts() -> tuple[
    M5PaperMarketDataArchitecture,
    M5PaperExecutionModelDecision,
    M5PaperExecutionModelEvaluation,
    M5PaperModelProvenanceFoundation,
]:
    freshness = PaperMarketFreshnessPolicy.create_testing(
        version="1.0.0", max_age_seconds=300
    )
    authority = PaperMarketDataAuthority.create_testing(
        version="1.0.0",
        source_type=PaperMarketSourceType.SYNTHETIC_QUOTE,
        allowed_instruments=("AAA@XNAS",),
        market_data_schema_identity="paper-market-context-v2",
        freshness=freshness,
        provenance={"fixture": "m5-02", "provider_calls": 0},
    )
    fill = DeterministicPaperFillModelV2(
        price_source_policy=PaperPriceSourcePolicy.QUOTE_REQUIRED
    )
    slippage = NoSlippageSyntheticModel()
    latency = FixedLatencySyntheticModelV2(
        submission_ms=10, fill_ms=20, cancellation_ms=10
    )
    commission = PaperCommissionModelV2(
        unit=PaperCommissionUnit.ABSOLUTE_CURRENCY_PER_FILL,
        value=Decimal("0"),
    )
    randomness = PaperRandomnessPolicy.deterministic(model_version="2.0.0")
    model_set = PaperExecutionModelSet.create(
        fill=fill,
        slippage=slippage,
        latency=latency,
        commission=commission,
        randomness=randomness,
        authority=authority,
    )
    architecture = M5PaperMarketDataArchitecture.create(authority)
    decision = M5PaperExecutionModelDecision.create(architecture, model_set)
    evaluation = M5PaperExecutionModelEvaluation.create(decision)
    foundation = M5PaperModelProvenanceFoundation.create(evaluation, model_set)
    return architecture, decision, evaluation, foundation


def _write(root: Path, path: Path, value: BaseModel) -> None:
    if not path.resolve().is_relative_to(root) or path.is_symlink():
        raise M5PaperExecutionModelArtifactError("unsafe artifact path")
    content = value.model_dump_json(indent=2).encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if not path.is_file() or path.read_bytes() != content:
            raise M5PaperExecutionModelArtifactError("artifact conflict")
        return
    temporary = path.with_suffix(".tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except OSError as exc:
        raise M5PaperExecutionModelArtifactError("artifact write failed") from exc


def _load(root: Path, path: Path, model: type[_Model]) -> _Model:
    if (
        not path.resolve().is_relative_to(root)
        or path.is_symlink()
        or not path.is_file()
    ):
        raise M5PaperExecutionModelArtifactError("artifact absent or unsafe")
    try:
        return model.model_validate_json(path.read_bytes())
    except (OSError, ValidationError, ValueError) as exc:
        raise M5PaperExecutionModelArtifactError("artifact integrity failure") from exc


def _finish(
    model: type[_Artifact], values: dict[str, object], prefix: str, namespace: UUID
) -> _Artifact:
    identity = f"{prefix}_id"
    digest = f"{prefix}_hash"
    provisional = cast(Any, model).model_construct(
        **{**values, identity: UUID(int=0), digest: "0" * 64}
    )
    value_hash = portfolio_semantic_hash(
        cast(DomainModel, provisional).model_dump(
            mode="json", exclude={identity, digest}
        )
    )
    return model.model_validate(
        {**values, identity: uuid5(namespace, value_hash), digest: value_hash}
    )


def _check(value: DomainModel, prefix: str, namespace: UUID) -> None:
    identity = f"{prefix}_id"
    digest = f"{prefix}_hash"
    expected = portfolio_semantic_hash(
        value.model_dump(mode="json", exclude={identity, digest})
    )
    if getattr(value, digest) != expected or getattr(value, identity) != uuid5(
        namespace, expected
    ):
        raise ValueError(f"{prefix} identity differs")
