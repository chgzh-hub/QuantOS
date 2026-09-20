"""Append-only provenance correction for the M1-32 formal evaluation."""

from __future__ import annotations

import hashlib
from typing import Any, Literal, Self, cast
from uuid import UUID, uuid5

from pydantic import model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.exposure_control_development_evaluation_models import (
    ExposureControlDevelopmentEvaluation,
)

AMENDMENT_VERSION: Literal[1] = 1
AMENDMENT_NAMESPACE = UUID("1bfa5722-8d3f-5b58-a991-a40238b89b13")
BASE_GIT_COMMIT = "84c43729e756eeded8a9f5111eb28db45116cb3a"
FIX_SCOPE = (
    "store exact aggregate position cost basis",
    "allocate partial-sale cost basis at 18-decimal persistence precision",
    "preserve aggregate cost basis across split quantity adjustment",
    "use execution price as initial mark until a market mark exists",
)


class ExposureControlDevelopmentProvenanceAmendment(DomainModel):
    """Bind the immutable evaluation to the accounting source actually executed."""

    amendment_version: Literal[1] = AMENDMENT_VERSION
    amendment_id: UUID
    original_evaluation_id: UUID
    original_evaluation_hash: Sha256Hex
    original_code_provenance_hash: Sha256Hex
    base_git_commit: Literal["84c43729e756eeded8a9f5111eb28db45116cb3a"]
    base_portfolio_sha256: Sha256Hex
    executed_portfolio_sha256: Sha256Hex
    authorization: Literal[
        "USER_AUTHORIZED_APPEND_ONLY_ACCOUNTING_PRECISION_PROVENANCE_CORRECTION"
    ]
    defect_classification: Literal[
        "PRE_EXECUTION_DECIMAL_COST_BASIS_PRECISION_DEFECT_FIX"
    ]
    accounting_semantics: Literal["CORPORATE_ACTION_ACCOUNTING_V1_UNCHANGED"]
    fix_scope: tuple[str, str, str, str]
    strict_pnl_conservation_preserved: Literal[True]
    candidate_set_unchanged: Literal[True]
    selection_rule_unchanged: Literal[True]
    formal_results_unchanged: Literal[True]
    original_evaluation_artifact_preserved: Literal[True]
    successful_pre_fix_formal_evaluation_exists: Literal[False]
    formal_run_repeated_by_amendment: Literal[False]
    database_rows_rewritten_by_amendment: Literal[False]
    logical_observation_delta: Literal[0]
    selected_candidate: Literal["0.25", "0.50", "NONE"]
    validation_state: Literal["NOT_EXECUTED_FOR_EXPOSURE_CONTROL"]
    validation_strategy_runs: Literal[0]
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    provider_calls: Literal[0]
    amendment_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_amendment(self) -> Self:
        if self.base_portfolio_sha256 == self.executed_portfolio_sha256:
            raise ValueError("Provenance amendment requires a changed source identity.")
        if self.fix_scope != FIX_SCOPE:
            raise ValueError("Accounting precision fix scope differs.")
        expected_hash = compute_provenance_amendment_hash(self)
        if self.amendment_hash != expected_hash:
            raise ValueError("Provenance amendment hash is inconsistent.")
        if self.amendment_id != uuid5(AMENDMENT_NAMESPACE, expected_hash):
            raise ValueError("Provenance amendment ID is inconsistent.")
        return self


def provenance_amendment_document(
    amendment: ExposureControlDevelopmentProvenanceAmendment,
) -> dict[str, object]:
    return amendment.model_dump(
        mode="json", exclude={"amendment_id", "amendment_hash"}
    )


def compute_provenance_amendment_hash(
    amendment: ExposureControlDevelopmentProvenanceAmendment,
) -> str:
    return hashlib.sha256(
        canonical_json_bytes(provenance_amendment_document(amendment))
    ).hexdigest()


def finalize_provenance_amendment(
    evaluation: ExposureControlDevelopmentEvaluation,
    *,
    base_portfolio_sha256: str,
    executed_portfolio_sha256: str,
) -> ExposureControlDevelopmentProvenanceAmendment:
    values: dict[str, object] = {
        "original_evaluation_id": evaluation.evaluation_id,
        "original_evaluation_hash": evaluation.evaluation_hash,
        "original_code_provenance_hash": hashlib.sha256(
            evaluation.code_provenance.encode("utf-8")
        ).hexdigest(),
        "base_git_commit": BASE_GIT_COMMIT,
        "base_portfolio_sha256": base_portfolio_sha256,
        "executed_portfolio_sha256": executed_portfolio_sha256,
        "authorization": (
            "USER_AUTHORIZED_APPEND_ONLY_ACCOUNTING_PRECISION_PROVENANCE_CORRECTION"
        ),
        "defect_classification": (
            "PRE_EXECUTION_DECIMAL_COST_BASIS_PRECISION_DEFECT_FIX"
        ),
        "accounting_semantics": "CORPORATE_ACTION_ACCOUNTING_V1_UNCHANGED",
        "fix_scope": FIX_SCOPE,
        "strict_pnl_conservation_preserved": True,
        "candidate_set_unchanged": True,
        "selection_rule_unchanged": True,
        "formal_results_unchanged": True,
        "original_evaluation_artifact_preserved": True,
        "successful_pre_fix_formal_evaluation_exists": False,
        "formal_run_repeated_by_amendment": False,
        "database_rows_rewritten_by_amendment": False,
        "logical_observation_delta": 0,
        "selected_candidate": evaluation.selected_candidate,
        "validation_state": evaluation.validation_state,
        "validation_strategy_runs": evaluation.validation_strategy_runs,
        "year_2027_state": evaluation.year_2027_state,
        "provider_calls": evaluation.provider_calls,
    }
    provisional = ExposureControlDevelopmentProvenanceAmendment.model_construct(
        **cast(Any, values), amendment_id=UUID(int=0), amendment_hash="0" * 64
    )
    amendment_hash = compute_provenance_amendment_hash(provisional)
    return ExposureControlDevelopmentProvenanceAmendment.model_validate(
        {
            **values,
            "amendment_id": uuid5(AMENDMENT_NAMESPACE, amendment_hash),
            "amendment_hash": amendment_hash,
        }
    )
