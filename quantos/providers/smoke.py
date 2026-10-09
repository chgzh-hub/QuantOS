"""Sanitized read-only provider smoke evidence.

The result deliberately contains no credential, endpoint, raw payload, price, or
account field.  It is engineering evidence and never governance authority.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Literal, Self

from pydantic import model_validator

from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.execution.paper_feed_models import FeedSealedModel
from quantos.providers.operational_models import OperationalProvider


class ProviderSmokeOutcome(StrEnum):
    NOT_RUN_CONFIGURATION_MISSING = "NOT_RUN_CONFIGURATION_MISSING"
    NOT_RUN_ENVIRONMENT_UNAVAILABLE = "NOT_RUN_ENVIRONMENT_UNAVAILABLE"
    PASSED = "PASSED"
    FAILED = "FAILED"


class SmokeCheckState(StrEnum):
    NOT_RUN = "NOT_RUN"
    PASS = "PASS"
    FAIL = "FAIL"


class ProviderSmokeValidationResult(FeedSealedModel):
    provider: OperationalProvider
    run_mode: Literal["READ_ONLY_MARKET_DATA"] = "READ_ONLY_MARKET_DATA"
    validated_at: UtcDateTime
    configuration_status: NonEmptyStr
    connectivity: SmokeCheckState
    authentication: SmokeCheckState
    capability: NonEmptyStr
    instruments: tuple[NonEmptyStr, ...]
    freshness: SmokeCheckState
    mapping: SmokeCheckState
    network_calls: int
    trading_calls: Literal[0] = 0
    outcome: ProviderSmokeOutcome
    reason_codes: tuple[NonEmptyStr, ...]
    raw_payload_retained: Literal[False] = False
    secret_values_retained: Literal[False] = False
    governance_authority_created: Literal[False] = False
    paper_enabled: Literal[False] = False
    live_enabled: Literal[False] = False

    @model_validator(mode="after")
    def evidence_is_conservative(self) -> Self:
        if self.network_calls < 0:
            raise ValueError("PROVIDER_SMOKE_NETWORK_CALL_COUNT_INVALID")
        passed = (
            self.connectivity is SmokeCheckState.PASS
            and self.authentication is SmokeCheckState.PASS
            and self.freshness is SmokeCheckState.PASS
            and self.mapping is SmokeCheckState.PASS
            and bool(self.instruments)
            and self.network_calls > 0
            and not self.reason_codes
        )
        if (self.outcome is ProviderSmokeOutcome.PASSED) != passed:
            raise ValueError("PROVIDER_SMOKE_OUTCOME_OVERCLAIM")
        if self.outcome in {
            ProviderSmokeOutcome.NOT_RUN_CONFIGURATION_MISSING,
            ProviderSmokeOutcome.NOT_RUN_ENVIRONMENT_UNAVAILABLE,
        } and (
            self.network_calls != 0
            or self.connectivity is not SmokeCheckState.NOT_RUN
            or self.authentication is not SmokeCheckState.NOT_RUN
            or self.freshness is not SmokeCheckState.NOT_RUN
            or self.mapping is not SmokeCheckState.NOT_RUN
            or self.instruments
        ):
            raise ValueError("PROVIDER_SMOKE_NOT_RUN_EVIDENCE_INVALID")
        return self
