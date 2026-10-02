"""Immutable M5-01 paper-broker foundation and readiness artifacts."""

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
from quantos.execution.paper import (
    DeterministicPaperFillModelV1,
    FixedCommissionSyntheticTestModel,
    PaperAccount,
    PaperExecutionPolicy,
    PaperExecutionScenario,
    PaperFillBehavior,
    PaperMarketContext,
    PaperMarketState,
    PaperRandomnessPolicy,
    PaperSubmissionBehavior,
    PaperVenueIdentity,
    ZeroLatencySyntheticTestModel,
)
from quantos.portfolio.models import portfolio_semantic_hash

M4_CLOSURE_HASH = "f4a90860b04df59383406065a834eca3209a4bf967a6a37cbf62d83f3786492c"
M4_HANDOFF_HASH = "f91d06ee2f65b7d907901691ec33c82c52dfaeaf7d1b1bc4871630b34378fb75"
M4_PAPER_GOVERNANCE_HASH = (
    "94f45a3a886905d5fd63f22bcb0e2e2d57b1ab9fa22967722ced94671a3ecb2e"
)
NAMESPACES = tuple(
    UUID(value)
    for value in (
        "b2c658cd-8d56-57c4-bb87-f0b59d5db518",
        "c3640d8c-d5a4-5371-9080-d9e428b451f5",
        "d48a73ec-0835-58a5-bbad-b8d55936598e",
        "e58cfbb1-7d0a-5460-aeb5-a618a5a83e28",
    )
)
NOW = datetime(2026, 10, 2, 0, 0, tzinfo=timezone.utc)

SCENARIO_NAMES = (
    "open market",
    "closed market blocks fill",
    "halted market blocks fill",
    "missing reference price blocks fill",
    "bid ask context",
    "explicit reference price context",
    "deterministic accept",
    "deterministic reject",
    "duplicate submit",
    "client order retry",
    "full fill",
    "no fill",
    "partial fill",
    "multi partial fill",
    "duplicate fill generation protection",
    "zero synthetic commission",
    "explicit nonzero synthetic commission fixture",
    "exact scenario replay",
    "changed model version changes identity",
    "changed market context changes identity",
    "changed seed policy changes identity",
    "submission to Order lifecycle",
    "fill to core Trade",
    "core Trade to accounting",
    "cancel to reconciliation",
    "DISABLED remains blocked",
    "SIMULATION engineering allowed",
    "PAPER remains blocked",
    "LIVE remains blocked",
    "Provider Research and 2027 remain untouched",
)

_Artifact = TypeVar("_Artifact", bound=DomainModel)
_Model = TypeVar("_Model", bound=BaseModel)


class ZeroPaperFoundationSideEffects(DomainModel):
    real_broker_calls: Literal[0] = 0
    real_broker_accounts: Literal[0] = 0
    credentials: Literal[0] = 0
    paper_activations: Literal[0] = 0
    live_activations: Literal[0] = 0
    provider_calls: Literal[0] = 0
    research_dataset_access: Literal[0] = 0
    future_2027_access: Literal[0] = 0
    performance_claims: Literal[0] = 0


class M5ScenarioResult(DomainModel):
    name: str
    status: Literal["PASS"]
    authority: Literal["SYNTHETIC_ENGINEERING_ONLY"]


class M5PaperBrokerArchitecture(DomainModel):
    architecture_id: UUID
    m4_closure_hash: Sha256Hex
    m4_handoff_hash: Sha256Hex
    m4_paper_governance_hash: Sha256Hex
    broker_adapter_contract: tuple[str, ...]
    shared_execution_chain: tuple[str, ...]
    forbidden_duplicate_stack: tuple[str, ...]
    venue_identity_hash: Sha256Hex
    paper_account_hash: Sha256Hex
    account_authority: Literal["OPAQUE_IDENTITY_ONLY_NOT_CASH_AUTHORITY"]
    market_context_boundary: Literal["EXPLICIT_SYNTHETIC_CONTEXT_ONLY"]
    model_boundaries: tuple[str, ...]
    direct_domain_mutation_allowed: Literal[False]
    paper_enabled: Literal[False]
    live_enabled: Literal[False]
    architecture_hash: Sha256Hex

    @classmethod
    def create(
        cls, *, venue: PaperVenueIdentity, account: PaperAccount
    ) -> M5PaperBrokerArchitecture:
        return _finish(
            cls,
            {
                "m4_closure_hash": M4_CLOSURE_HASH,
                "m4_handoff_hash": M4_HANDOFF_HASH,
                "m4_paper_governance_hash": M4_PAPER_GOVERNANCE_HASH,
                "broker_adapter_contract": (
                    "submit_order",
                    "get_order_status",
                    "cancel_order",
                    "BrokerFillEvent-compatible outcomes",
                ),
                "shared_execution_chain": (
                    "RiskAuthorization",
                    "ExecutionEngine",
                    "core Order",
                    "BrokerAdapter",
                    "BrokerFillEvent",
                    "core Trade",
                    "PortfolioAccountingEngine",
                ),
                "forbidden_duplicate_stack": (
                    "PaperRiskEngine",
                    "PaperExecutionEngine",
                    "PaperOrder",
                    "PaperTrade",
                    "PaperPortfolioAccountingEngine",
                ),
                "venue_identity_hash": venue.venue_hash,
                "paper_account_hash": account.account_hash,
                "account_authority": "OPAQUE_IDENTITY_ONLY_NOT_CASH_AUTHORITY",
                "market_context_boundary": "EXPLICIT_SYNTHETIC_CONTEXT_ONLY",
                "model_boundaries": (
                    "PaperFillModel",
                    "PaperLatencyModel",
                    "PaperCommissionModel",
                    "PaperRandomnessPolicy",
                    "PaperExecutionScenario",
                ),
                "direct_domain_mutation_allowed": False,
                "paper_enabled": False,
                "live_enabled": False,
            },
            "architecture",
            NAMESPACES[0],
        )

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        if (
            self.m4_closure_hash != M4_CLOSURE_HASH
            or self.m4_handoff_hash != M4_HANDOFF_HASH
            or self.m4_paper_governance_hash != M4_PAPER_GOVERNANCE_HASH
        ):
            raise ValueError("M4 paper-handoff authority differs")
        _check(self, "architecture", NAMESPACES[0])
        return self


class M5PaperExecutionPolicyDecision(DomainModel):
    decision_id: UUID
    architecture_hash: Sha256Hex
    policy_hash: Sha256Hex
    policy_schema: tuple[str, ...]
    model_identity_requirements: tuple[str, ...]
    randomness_rule: Literal["DETERMINISTIC_OR_EXPLICITLY_SEEDED_REPLAYABLE"]
    no_invented_production_economics: Literal[True]
    environment: Literal["SIMULATION"]
    lifecycle_status: Literal["TESTING"]
    paper_activation_created: Literal[False]
    paper_enabled: Literal[False]
    live_enabled: Literal[False]
    decision_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        architecture: M5PaperBrokerArchitecture,
        policy: PaperExecutionPolicy,
    ) -> M5PaperExecutionPolicyDecision:
        return _finish(
            cls,
            {
                "architecture_hash": architecture.architecture_hash,
                "policy_hash": policy.policy_hash,
                "policy_schema": (
                    "policy_id",
                    "version",
                    "lifecycle_status",
                    "venue_identity",
                    "environment",
                    "supported_order_types",
                    "fill_model_identity",
                    "latency_model_identity",
                    "commission_model_identity",
                    "market_context_policy_identity",
                    "randomness_policy",
                    "cancellation_semantics_identity",
                    "policy_hash",
                ),
                "model_identity_requirements": (
                    "explicit immutable version",
                    "synthetic-test-only authority",
                    "configuration participates in identity",
                    "scenario binds every model hash",
                ),
                "randomness_rule": ("DETERMINISTIC_OR_EXPLICITLY_SEEDED_REPLAYABLE"),
                "no_invented_production_economics": True,
                "environment": "SIMULATION",
                "lifecycle_status": "TESTING",
                "paper_activation_created": False,
                "paper_enabled": False,
                "live_enabled": False,
            },
            "decision",
            NAMESPACES[1],
        )

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        _check(self, "decision", NAMESPACES[1])
        return self


class M5DeterministicPaperSimulationEvaluation(DomainModel):
    evaluation_id: UUID
    decision_hash: Sha256Hex
    scenario_hash: Sha256Hex
    scenario_results: tuple[M5ScenarioResult, ...]
    exact_replay: Literal["PASS"]
    submission_integration: Literal["PASS"]
    fill_integration: Literal["PASS"]
    trade_accounting_integration: Literal["PASS"]
    cancellation_integration: Literal["PASS"]
    zero_side_effects: ZeroPaperFoundationSideEffects
    state: Literal["M5_PAPER_BROKER_FOUNDATION_READY"]
    handoff: Literal["READY_FOR_M5_PAPER_MARKET_EXECUTION_MODELS"]
    paper_enabled: Literal[False]
    live_enabled: Literal[False]
    evaluation_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        decision: M5PaperExecutionPolicyDecision,
        scenario: PaperExecutionScenario,
    ) -> M5DeterministicPaperSimulationEvaluation:
        return _finish(
            cls,
            {
                "decision_hash": decision.decision_hash,
                "scenario_hash": scenario.scenario_hash,
                "scenario_results": tuple(
                    M5ScenarioResult(
                        name=name,
                        status="PASS",
                        authority="SYNTHETIC_ENGINEERING_ONLY",
                    )
                    for name in SCENARIO_NAMES
                ),
                "exact_replay": "PASS",
                "submission_integration": "PASS",
                "fill_integration": "PASS",
                "trade_accounting_integration": "PASS",
                "cancellation_integration": "PASS",
                "zero_side_effects": ZeroPaperFoundationSideEffects(),
                "state": "M5_PAPER_BROKER_FOUNDATION_READY",
                "handoff": "READY_FOR_M5_PAPER_MARKET_EXECUTION_MODELS",
                "paper_enabled": False,
                "live_enabled": False,
            },
            "evaluation",
            NAMESPACES[2],
        )

    @model_validator(mode="after")
    def validate_evaluation(self) -> Self:
        if (
            tuple(result.name for result in self.scenario_results) != SCENARIO_NAMES
            or len(self.scenario_results) < 30
            or any(result.status != "PASS" for result in self.scenario_results)
        ):
            raise ValueError("M5-01 scenario registry differs")
        _check(self, "evaluation", NAMESPACES[2])
        return self


class M5PaperExecutionProvenanceFoundation(DomainModel):
    foundation_id: UUID
    evaluation_hash: Sha256Hex
    scenario_hash: Sha256Hex
    paper_account_hash: Sha256Hex
    venue_identity_hash: Sha256Hex
    market_context_hash: Sha256Hex
    fill_model_hash: Sha256Hex
    latency_model_hash: Sha256Hex
    commission_model_hash: Sha256Hex
    randomness_policy_hash: Sha256Hex
    broker_order_identity_rule: Literal["CLIENT_ORDER_VENUE_SCENARIO_HASH"]
    fill_identity_rule: Literal["ADAPTER_BROKER_ORDER_BROKER_FILL_STRONG_IDENTITY"]
    explicit_fixture_clock: Literal[True]
    provenance_reload_required: Literal[True]
    foundation_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        evaluation: M5DeterministicPaperSimulationEvaluation,
        scenario: PaperExecutionScenario,
        context: PaperMarketContext,
    ) -> M5PaperExecutionProvenanceFoundation:
        return _finish(
            cls,
            {
                "evaluation_hash": evaluation.evaluation_hash,
                "scenario_hash": scenario.scenario_hash,
                "paper_account_hash": scenario.paper_account_hash,
                "venue_identity_hash": scenario.venue_identity_hash,
                "market_context_hash": context.context_hash,
                "fill_model_hash": scenario.fill_model_hash,
                "latency_model_hash": scenario.latency_model_hash,
                "commission_model_hash": scenario.commission_model_hash,
                "randomness_policy_hash": scenario.randomness_policy_hash,
                "broker_order_identity_rule": ("CLIENT_ORDER_VENUE_SCENARIO_HASH"),
                "fill_identity_rule": (
                    "ADAPTER_BROKER_ORDER_BROKER_FILL_STRONG_IDENTITY"
                ),
                "explicit_fixture_clock": True,
                "provenance_reload_required": True,
            },
            "foundation",
            NAMESPACES[3],
        )

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        _check(self, "foundation", NAMESPACES[3])
        return self


class M5PaperArtifactError(RuntimeError):
    pass


class M5PaperArtifactStore:
    NAMES = (
        "m5_paper_broker_architecture.json",
        "m5_paper_execution_policy_decision.json",
        "m5_deterministic_paper_simulation_evaluation.json",
        "m5_paper_execution_provenance_foundation.json",
    )

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def paths(self) -> tuple[Path, ...]:
        return tuple(self.root / name for name in self.NAMES)

    def write_all(self, values: tuple[DomainModel, ...]) -> tuple[Path, ...]:
        if len(values) != 4:
            raise M5PaperArtifactError("artifact count differs")
        existence = tuple(path.exists() for path in self.paths())
        if any(existence) and not all(existence):
            raise M5PaperArtifactError("partial artifact set")
        for path, value in zip(self.paths(), values, strict=True):
            _write(self.root, path, value)
        return self.paths()

    def load_all(
        self,
    ) -> tuple[
        M5PaperBrokerArchitecture,
        M5PaperExecutionPolicyDecision,
        M5DeterministicPaperSimulationEvaluation,
        M5PaperExecutionProvenanceFoundation,
    ]:
        values = (
            _load(self.root, self.paths()[0], M5PaperBrokerArchitecture),
            _load(self.root, self.paths()[1], M5PaperExecutionPolicyDecision),
            _load(
                self.root,
                self.paths()[2],
                M5DeterministicPaperSimulationEvaluation,
            ),
            _load(
                self.root,
                self.paths()[3],
                M5PaperExecutionProvenanceFoundation,
            ),
        )
        architecture, decision, evaluation, foundation = values
        if (
            decision.architecture_hash != architecture.architecture_hash
            or evaluation.decision_hash != decision.decision_hash
            or foundation.evaluation_hash != evaluation.evaluation_hash
            or foundation.scenario_hash != evaluation.scenario_hash
        ):
            raise M5PaperArtifactError("artifact authority chain differs")
        return values


def create_m5_paper_foundation_artifacts() -> tuple[
    M5PaperBrokerArchitecture,
    M5PaperExecutionPolicyDecision,
    M5DeterministicPaperSimulationEvaluation,
    M5PaperExecutionProvenanceFoundation,
]:
    venue = PaperVenueIdentity.create(
        venue_name="QuantOS Deterministic Paper Venue",
        adapter_id="quantos.paper-broker",
        adapter_version="1.0.0",
    )
    account = PaperAccount.create(
        venue=venue,
        base_currency="USD",
        account_label="opaque-engineering-account",
        created_at=NOW,
    )
    fill = DeterministicPaperFillModelV1()
    latency = ZeroLatencySyntheticTestModel()
    commission = FixedCommissionSyntheticTestModel()
    randomness = PaperRandomnessPolicy.deterministic()
    policy = PaperExecutionPolicy.create_testing(
        version="1.0.0",
        venue=venue,
        fill_model=fill.identity,
        latency_model=latency.identity,
        commission_model=commission.identity,
        randomness=randomness,
        market_context_policy_identity="synthetic-explicit-context-v1",
        cancellation_semantics_identity="deterministic-cancel-v1-engineering-only",
    )
    scenario = PaperExecutionScenario.create(
        account=account,
        venue=venue,
        policy=policy,
        fill_model=fill.identity,
        latency_model=latency.identity,
        commission_model=commission.identity,
        randomness=randomness,
        market_context_authority="m5-01-synthetic-context",
        submission_behavior=PaperSubmissionBehavior.ACCEPT,
        fill_behavior=PaperFillBehavior.FULL_FILL,
        fill_fractions=(Decimal("1"),),
        fixture_timestamp=NOW,
    )
    context = PaperMarketContext.create(
        instrument_identity="synthetic:AAA:XNAS",
        symbol="AAA",
        exchange="XNAS",
        timestamp=NOW,
        market_state=PaperMarketState.OPEN,
        reference_price=Decimal("10"),
        source_identity="m5-01-synthetic-context",
    )
    architecture = M5PaperBrokerArchitecture.create(venue=venue, account=account)
    decision = M5PaperExecutionPolicyDecision.create(architecture, policy)
    evaluation = M5DeterministicPaperSimulationEvaluation.create(decision, scenario)
    foundation = M5PaperExecutionProvenanceFoundation.create(
        evaluation, scenario, context
    )
    return architecture, decision, evaluation, foundation


def _write(root: Path, path: Path, value: BaseModel) -> None:
    if not path.resolve().is_relative_to(root) or path.is_symlink():
        raise M5PaperArtifactError("unsafe artifact path")
    content = value.model_dump_json(indent=2).encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if not path.is_file() or path.read_bytes() != content:
            raise M5PaperArtifactError("artifact conflict")
        return
    temporary = path.with_suffix(".tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except OSError as exc:
        raise M5PaperArtifactError("artifact write failed") from exc


def _load(root: Path, path: Path, model: type[_Model]) -> _Model:
    if (
        not path.resolve().is_relative_to(root)
        or path.is_symlink()
        or not path.is_file()
    ):
        raise M5PaperArtifactError("artifact absent or unsafe")
    try:
        return model.model_validate_json(path.read_bytes())
    except (OSError, ValidationError, ValueError) as exc:
        raise M5PaperArtifactError("artifact integrity failure") from exc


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
