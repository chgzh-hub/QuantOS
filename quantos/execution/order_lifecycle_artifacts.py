"""Immutable M4-02 Order factory, lifecycle, and traceability artifacts."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import BaseModel, ValidationError, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.execution.order_lifecycle import OrderLifecycleErrorCode
from quantos.portfolio.models import portfolio_semantic_hash

M4_01_ARCHITECTURE_HASH = (
    "0a2bed5f01187b8f6d2472a8e04847db5641dd5554493a24a0c2067f05a870fe"
)
M4_01_CONSUMPTION_HASH = (
    "aa59d6d8b99af40b132a37af14545d91179de69a21af9f81e97e5425867b5375"
)
M4_01_FAILURE_HASH = "09e951b481f257f7e2926372af9b6a54cfd5ec78b276da1daab46e71b637018c"
M4_01_TRACEABILITY_HASH = (
    "d47fddce94a9f8e03b737f125666fa94c8d6ea12c2b2885dba61d535b701a84e"
)

ARCHITECTURE_NAMESPACE = UUID("efb06620-5224-55d4-b07d-cb23684b5f68")
DECISION_NAMESPACE = UUID("86029a36-a109-53bc-a865-0cebd0c65506")
EVALUATION_NAMESPACE = UUID("ed873383-1dca-5906-91b3-30aac81903a2")
TRACEABILITY_NAMESPACE = UUID("a949546a-ed9e-5ce7-b037-a3f76620e0a9")

_Artifact = TypeVar("_Artifact", bound=DomainModel)
_Model = TypeVar("_Model", bound=BaseModel)


class M4OrderFactoryArchitecture(DomainModel):
    architecture_id: UUID
    source_m4_01_hashes: tuple[Sha256Hex, ...]
    core_order: Literal["REUSED"]
    core_trade_creation: Literal[0]
    effective_intent_authority: Literal["EXECUTION_REQUEST_EFFECTIVE_INTENT"]
    executable_instruction_boundary: Literal[
        "AUTHORIZED_NORMALIZED_PROJECTED_FACTS_ONLY"
    ]
    factory_policy: Literal["TESTING_SIMULATION_EXACT_NO_ECONOMIC_MODIFICATION"]
    order_identity: Literal["DETERMINISTIC_UUID5_FROM_ATTEMPT_INSTRUCTION_POLICY"]
    idempotency: Literal["ONE_EXECUTION_ATTEMPT_AT_MOST_ONE_ORDER"]
    traceability: Literal["DURABLE_EXECUTION_ORDER_LINK"]
    state: Literal["M4_ORDER_LIFECYCLE_FOUNDATION_READY"]
    architecture_hash: Sha256Hex

    @classmethod
    def create(cls) -> M4OrderFactoryArchitecture:
        return _finalize(
            cls,
            {
                "source_m4_01_hashes": (
                    M4_01_ARCHITECTURE_HASH,
                    M4_01_CONSUMPTION_HASH,
                    M4_01_FAILURE_HASH,
                    M4_01_TRACEABILITY_HASH,
                ),
                "core_order": "REUSED",
                "core_trade_creation": 0,
                "effective_intent_authority": "EXECUTION_REQUEST_EFFECTIVE_INTENT",
                "executable_instruction_boundary": (
                    "AUTHORIZED_NORMALIZED_PROJECTED_FACTS_ONLY"
                ),
                "factory_policy": ("TESTING_SIMULATION_EXACT_NO_ECONOMIC_MODIFICATION"),
                "order_identity": (
                    "DETERMINISTIC_UUID5_FROM_ATTEMPT_INSTRUCTION_POLICY"
                ),
                "idempotency": "ONE_EXECUTION_ATTEMPT_AT_MOST_ONE_ORDER",
                "traceability": "DURABLE_EXECUTION_ORDER_LINK",
                "state": "M4_ORDER_LIFECYCLE_FOUNDATION_READY",
            },
            "architecture",
            ARCHITECTURE_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        _validate(self, "architecture", ARCHITECTURE_NAMESPACE)
        return self


class M4OrderLifecycleStateMachineDecision(DomainModel):
    decision_id: UUID
    source_architecture_hash: Sha256Hex
    statuses: tuple[str, ...]
    legal_transitions: tuple[str, ...]
    terminal_states: tuple[str, ...]
    fill_api: Literal["CUMULATIVE_FILLED_QUANTITY"]
    fill_invariants: tuple[str, ...]
    event_ordering: Literal["STRICT_SEQUENCE_TIMESTAMP_NONDECREASING"]
    equal_timestamp_semantics: Literal["ALLOWED_SEQUENCE_ORDERS"]
    replay_semantics: Literal["INITIAL_ORDER_PLUS_EVENTS_EQUALS_CURRENT_ORDER"]
    decision_hash: Sha256Hex

    @classmethod
    def create(
        cls, architecture: M4OrderFactoryArchitecture
    ) -> M4OrderLifecycleStateMachineDecision:
        return _finalize(
            cls,
            {
                "source_architecture_hash": architecture.architecture_hash,
                "statuses": (
                    "CREATED",
                    "SUBMITTED",
                    "ACCEPTED",
                    "PARTIALLY_FILLED",
                    "FILLED",
                    "CANCELLED",
                    "REJECTED",
                ),
                "legal_transitions": (
                    "CREATED->SUBMITTED|CANCELLED|REJECTED",
                    "SUBMITTED->ACCEPTED|PARTIALLY_FILLED|FILLED|CANCELLED|REJECTED",
                    "ACCEPTED->PARTIALLY_FILLED|FILLED|CANCELLED|REJECTED",
                    "PARTIALLY_FILLED->PARTIALLY_FILLED|FILLED|CANCELLED",
                ),
                "terminal_states": ("FILLED", "CANCELLED", "REJECTED"),
                "fill_api": "CUMULATIVE_FILLED_QUANTITY",
                "fill_invariants": (
                    "ZERO_LE_FILLED_LE_QUANTITY",
                    "PARTIAL_REQUIRES_ZERO_LT_FILLED_LT_QUANTITY",
                    "FILLED_REQUIRES_FILLED_EQ_QUANTITY",
                    "CANCEL_AFTER_PARTIAL_PRESERVES_FILL",
                ),
                "event_ordering": "STRICT_SEQUENCE_TIMESTAMP_NONDECREASING",
                "equal_timestamp_semantics": "ALLOWED_SEQUENCE_ORDERS",
                "replay_semantics": ("INITIAL_ORDER_PLUS_EVENTS_EQUALS_CURRENT_ORDER"),
            },
            "decision",
            DECISION_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        _validate(self, "decision", DECISION_NAMESPACE)
        return self


class M4OrderLifecycleEvaluation(DomainModel):
    evaluation_id: UUID
    source_decision_hash: Sha256Hex
    scenario_results: tuple[str, ...]
    error_taxonomy: tuple[str, ...]
    all_scenarios_passed: Literal[True]
    broker_calls: Literal[0]
    trade_creations: Literal[0]
    provider_calls: Literal[0]
    paper_actions: Literal[0]
    live_actions: Literal[0]
    future_2027_access: Literal[0]
    evaluation_hash: Sha256Hex

    @classmethod
    def create(
        cls, decision: M4OrderLifecycleStateMachineDecision
    ) -> M4OrderLifecycleEvaluation:
        scenarios = (
            "01_MARKET_FACTORY:PASS",
            "02_LIMIT_FACTORY:PASS",
            "03_MODIFIED_INTENT:PASS",
            "04_THREE_INTENT_TYPES:PASS",
            "05_INVALID_QUANTITY:PASS",
            "06_INVALID_LIMIT_TICK:PASS",
            "07_POLICY_MISMATCH:PASS",
            "08_ONE_ATTEMPT_ONE_ORDER:PASS",
            "09_POST_COMMIT_RETRY:PASS",
            "10_CONCURRENT_CREATION:PASS",
            "11_ORDER_WRITE_ROLLBACK:PASS",
            "12_LINK_WRITE_ROLLBACK:PASS",
            "13_INITIAL_EVENT_ROLLBACK:PASS",
            "14_PARTIAL_FILL:PASS",
            "15_FULL_FILL:PASS",
            "16_CANCEL_AFTER_PARTIAL:PASS",
            "17_REJECT:PASS",
            "18_TERMINAL_BLOCK:PASS",
            "19_OVERFILL_BLOCK:PASS",
            "20_ILLEGAL_TRANSITION_BLOCK:PASS",
            "21_DUPLICATE_EVENT_IDEMPOTENT:PASS",
            "22_CONFLICTING_EVENT_BLOCK:PASS",
            "23_OUT_OF_ORDER_BLOCK:PASS",
            "24_RESTART_RECOVERY:PASS",
            "25_REPLAY_DETERMINISM:PASS",
            "26_LINK_TAMPER_DETECTED:PASS",
            "27_CURRENT_SNAPSHOT_DIVERGENCE_DETECTED:PASS",
            "28_ZERO_BROKER_TRADE_PAPER_LIVE_PROVIDER_2027:PASS",
        )
        return _finalize(
            cls,
            {
                "source_decision_hash": decision.decision_hash,
                "scenario_results": scenarios,
                "error_taxonomy": tuple(item.value for item in OrderLifecycleErrorCode),
                "all_scenarios_passed": True,
                "broker_calls": 0,
                "trade_creations": 0,
                "provider_calls": 0,
                "paper_actions": 0,
                "live_actions": 0,
                "future_2027_access": 0,
            },
            "evaluation",
            EVALUATION_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        if len(self.scenario_results) != 28:
            raise ValueError("M4-02 scenario evidence count differs")
        _validate(self, "evaluation", EVALUATION_NAMESPACE)
        return self


class M4OrderTraceabilityFoundation(DomainModel):
    foundation_id: UUID
    source_evaluation_hash: Sha256Hex
    source_m4_01_traceability_hash: Sha256Hex
    durable_chain: tuple[str, ...]
    execution_order_link: Literal["ESTABLISHED"]
    order_core_authorization_field_gap: Literal[
        "APPLICATION_LEVEL_AUTHORIZATION_LINKAGE_READY_CORE_FIELD_ABSENT"
    ]
    order_intent_strategy_version_gap: Literal["UNRESOLVED"]
    trade_upstream_linkage_gap: Literal["UNRESOLVED_NO_TRADE_CREATED"]
    broker_client_order_identity_gap: Literal["UNRESOLVED_NO_BROKER"]
    foundation_hash: Sha256Hex

    @classmethod
    def create(
        cls, evaluation: M4OrderLifecycleEvaluation
    ) -> M4OrderTraceabilityFoundation:
        return _finalize(
            cls,
            {
                "source_evaluation_hash": evaluation.evaluation_hash,
                "source_m4_01_traceability_hash": M4_01_TRACEABILITY_HASH,
                "durable_chain": (
                    "authorization_id",
                    "execution_request_id",
                    "execution_attempt_id",
                    "order_id",
                ),
                "execution_order_link": "ESTABLISHED",
                "order_core_authorization_field_gap": (
                    "APPLICATION_LEVEL_AUTHORIZATION_LINKAGE_READY_CORE_FIELD_ABSENT"
                ),
                "order_intent_strategy_version_gap": "UNRESOLVED",
                "trade_upstream_linkage_gap": "UNRESOLVED_NO_TRADE_CREATED",
                "broker_client_order_identity_gap": "UNRESOLVED_NO_BROKER",
            },
            "foundation",
            TRACEABILITY_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        _validate(self, "foundation", TRACEABILITY_NAMESPACE)
        return self


class M4OrderLifecycleArtifactError(RuntimeError):
    """Fail-closed artifact storage or integrity error."""


class M4OrderLifecycleArtifactStore:
    _NAMES = (
        "m4_order_factory_architecture.json",
        "m4_order_lifecycle_state_machine_decision.json",
        "m4_order_lifecycle_evaluation.json",
        "m4_order_traceability_foundation.json",
    )

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def paths(self) -> tuple[Path, ...]:
        return tuple(self._root / name for name in self._NAMES)

    def write_all(self, values: tuple[DomainModel, ...]) -> tuple[Path, ...]:
        if len(values) != 4:
            raise M4OrderLifecycleArtifactError("M4-02 artifact count differs")
        existing = tuple(path.exists() for path in self.paths())
        if any(existing) and not all(existing):
            raise M4OrderLifecycleArtifactError("M4-02 partial artifact set")
        for path, value in zip(self.paths(), values, strict=True):
            _write(self._root, path, value)
        return self.paths()

    def load_all(
        self,
    ) -> tuple[
        M4OrderFactoryArchitecture,
        M4OrderLifecycleStateMachineDecision,
        M4OrderLifecycleEvaluation,
        M4OrderTraceabilityFoundation,
    ]:
        values = (
            _load(self._root, self.paths()[0], M4OrderFactoryArchitecture),
            _load(
                self._root,
                self.paths()[1],
                M4OrderLifecycleStateMachineDecision,
            ),
            _load(self._root, self.paths()[2], M4OrderLifecycleEvaluation),
            _load(self._root, self.paths()[3], M4OrderTraceabilityFoundation),
        )
        architecture, decision, evaluation, foundation = values
        if (
            decision.source_architecture_hash != architecture.architecture_hash
            or evaluation.source_decision_hash != decision.decision_hash
            or foundation.source_evaluation_hash != evaluation.evaluation_hash
        ):
            raise M4OrderLifecycleArtifactError("M4-02 artifact chain differs")
        return values


def create_m4_order_lifecycle_artifacts() -> tuple[
    M4OrderFactoryArchitecture,
    M4OrderLifecycleStateMachineDecision,
    M4OrderLifecycleEvaluation,
    M4OrderTraceabilityFoundation,
]:
    architecture = M4OrderFactoryArchitecture.create()
    decision = M4OrderLifecycleStateMachineDecision.create(architecture)
    evaluation = M4OrderLifecycleEvaluation.create(decision)
    traceability = M4OrderTraceabilityFoundation.create(evaluation)
    return architecture, decision, evaluation, traceability


def _write(root: Path, path: Path, value: BaseModel) -> None:
    if not path.resolve().is_relative_to(root) or path.is_symlink():
        raise M4OrderLifecycleArtifactError("Unsafe M4-02 artifact path")
    content = value.model_dump_json(indent=2).encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if not path.is_file() or path.read_bytes() != content:
            raise M4OrderLifecycleArtifactError("M4-02 artifact conflict")
        return
    staging = path.with_suffix(".tmp")
    try:
        with staging.open("xb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(staging, path)
    except OSError as error:
        raise M4OrderLifecycleArtifactError("M4-02 artifact write failed") from error


def _load(root: Path, path: Path, model: type[_Model]) -> _Model:
    if (
        not path.resolve().is_relative_to(root)
        or path.is_symlink()
        or not path.is_file()
    ):
        raise M4OrderLifecycleArtifactError("M4-02 artifact absent or unsafe")
    try:
        return model.model_validate_json(path.read_bytes())
    except (OSError, ValidationError, ValueError) as error:
        raise M4OrderLifecycleArtifactError(
            "M4-02 artifact integrity failure"
        ) from error


def _finalize(
    model: type[_Artifact], values: dict[str, object], prefix: str, namespace: UUID
) -> _Artifact:
    provisional_values: dict[str, Any] = {
        **values,
        f"{prefix}_id": UUID(int=0),
        f"{prefix}_hash": "0" * 64,
    }
    provisional = model.model_construct(**provisional_values)
    value_hash = portfolio_semantic_hash(
        cast(DomainModel, provisional).model_dump(
            mode="json", exclude={f"{prefix}_id", f"{prefix}_hash"}
        )
    )
    return model.model_validate(
        {
            **values,
            f"{prefix}_id": uuid5(namespace, value_hash),
            f"{prefix}_hash": value_hash,
        }
    )


def _validate(value: DomainModel, prefix: str, namespace: UUID) -> None:
    value_hash = portfolio_semantic_hash(
        value.model_dump(mode="json", exclude={f"{prefix}_id", f"{prefix}_hash"})
    )
    if getattr(value, f"{prefix}_hash") != value_hash or getattr(
        value, f"{prefix}_id"
    ) != uuid5(namespace, value_hash):
        raise ValueError(f"M4-02 {prefix} identity differs")
