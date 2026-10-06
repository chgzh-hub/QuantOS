"""Provider-preserving CN/US routing and conservative readiness aggregation."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Literal, Self

from pydantic import model_validator

from quantos.core.models.strategy import Sha256Hex
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.execution.market_rule_authority import MarketRuleAuthorityRouter
from quantos.execution.paper_feed_models import (
    FeedInstrument,
    FeedSealedModel,
    MarketFact,
    OperationalPaperMarketContext,
)
from quantos.execution.paper_feed_service import PaperMarketFeedService
from quantos.providers.operational_models import (
    DualMarketReadiness,
    MappingStatus,
    MarketFeedReadinessV2,
    OperationalMarket,
    OperationalProvider,
    ProviderInstrumentMappingCatalog,
    ProviderOperationalStatus,
)


class DualMarketInstrumentBinding(FeedSealedModel):
    instrument: FeedInstrument
    market: OperationalMarket
    provider: OperationalProvider
    mapping_hash: Sha256Hex
    rule_authority_hash: Sha256Hex

    @model_validator(mode="after")
    def provider_matches_market(self) -> Self:
        expected = {
            OperationalMarket.CN: OperationalProvider.QMT_GATEWAY,
            OperationalMarket.US: OperationalProvider.ALPACA_MARKET_DATA,
        }[self.market]
        if self.provider is not expected:
            raise ValueError("DUAL_MARKET_PROVIDER_BINDING_INVALID")
        return self


class PaperDualMarketInstrumentScope(FeedSealedModel):
    version: NonEmptyStr
    status: Literal["TEST_ONLY_CANDIDATE_SCOPE", "FORMAL_SCOPE"]
    bindings: tuple[DualMarketInstrumentBinding, ...]
    operator_reference: NonEmptyStr
    formal_allowlist_configured: bool

    @model_validator(mode="after")
    def scope_is_truthful(self) -> Self:
        if len({item.instrument.instrument_id for item in self.bindings}) != len(
            self.bindings
        ):
            raise ValueError("DUAL_MARKET_SCOPE_DUPLICATE_INSTRUMENT")
        if (
            self.status == "TEST_ONLY_CANDIDATE_SCOPE"
            and self.formal_allowlist_configured
        ):
            raise ValueError("TEST_SCOPE_CANNOT_BE_FORMAL")
        if self.status == "FORMAL_SCOPE" and not self.formal_allowlist_configured:
            raise ValueError("FORMAL_SCOPE_CONFIGURATION_MISSING")
        return self


class PaperDualMarketFeedCoordinator:
    """Routes by explicit mapping. It never substitutes providers across markets."""

    def __init__(
        self,
        *,
        cn_service: PaperMarketFeedService | None,
        us_service: PaperMarketFeedService | None,
        scope: PaperDualMarketInstrumentScope,
        mappings: ProviderInstrumentMappingCatalog,
        rule_router: MarketRuleAuthorityRouter,
        cn_real_validated: bool = False,
        us_real_validated: bool = False,
        operational_clock: Callable[[], datetime],
    ) -> None:
        self._services = {
            OperationalMarket.CN: cn_service,
            OperationalMarket.US: us_service,
        }
        self.scope = scope
        self.mappings = mappings
        self.rule_router = rule_router
        self._real_validated = {
            OperationalMarket.CN: cn_real_validated,
            OperationalMarket.US: us_real_validated,
        }
        self._operational_clock = operational_clock
        self._binding = {item.instrument.instrument_id: item for item in scope.bindings}

    def binding(self, instrument: FeedInstrument) -> DualMarketInstrumentBinding:
        item = self._binding.get(instrument.instrument_id)
        if item is None or item.instrument != instrument:
            raise ValueError("DUAL_MARKET_INSTRUMENT_NOT_IN_SCOPE")
        mapping = self.mappings.instrument(
            instrument, item.provider, self._operational_clock()
        )
        if mapping.content_hash != item.mapping_hash:
            raise ValueError("DUAL_MARKET_MAPPING_AUTHORITY_MISMATCH")
        rule = self.rule_router.authority(instrument)
        if rule.content_hash != item.rule_authority_hash:
            raise ValueError("DUAL_MARKET_RULE_AUTHORITY_MISMATCH")
        if (
            self.scope.status == "FORMAL_SCOPE"
            and mapping.status is MappingStatus.TEST_ONLY
        ):
            raise ValueError("FORMAL_SCOPE_CANNOT_USE_TEST_MAPPING")
        return item

    async def ingest(
        self,
        fact: MarketFact,
        now: UtcDateTime,
    ) -> OperationalPaperMarketContext | None:
        item = self.binding(fact.instrument)
        service = self._services[item.market]
        if service is None:
            raise ValueError("DUAL_MARKET_PROVIDER_NOT_CONFIGURED")
        if fact.provider_hash != service.session.provider.content_hash:
            raise ValueError("DUAL_MARKET_PROVIDER_FACT_MISMATCH")
        return await service.ingest(fact, now)

    async def readiness(
        self,
        now: UtcDateTime,
        required_markets: tuple[OperationalMarket, ...],
    ) -> DualMarketReadiness:
        cn = await self._market_readiness(OperationalMarket.CN, now)
        us = await self._market_readiness(OperationalMarket.US, now)
        selected = {OperationalMarket.CN: cn, OperationalMarket.US: us}
        aggregate = bool(required_markets) and all(
            selected[market].operationally_ready for market in required_markets
        )
        return DualMarketReadiness(
            cn=cn,
            us=us,
            required_markets=required_markets,
            aggregate_ready=aggregate,
        )

    async def _market_readiness(
        self,
        market: OperationalMarket,
        now: UtcDateTime,
    ) -> MarketFeedReadinessV2:
        service = self._services[market]
        provider = {
            OperationalMarket.CN: OperationalProvider.QMT_GATEWAY,
            OperationalMarket.US: OperationalProvider.ALPACA_MARKET_DATA,
        }[market]
        relevant = tuple(item for item in self.scope.bindings if item.market is market)
        rule_authority_valid = bool(relevant)
        for binding in relevant:
            try:
                rule = self.rule_router.authority(binding.instrument)
            except RuntimeError:
                rule_authority_valid = False
                break
            if rule.content_hash != binding.rule_authority_hash:
                rule_authority_valid = False
                break
        configured = service is not None
        connected = bool(service is not None and await service.health())
        subscribed = bool(service is not None and service.session.subscriptions)
        technical_ready = bool(service is not None and await service.readiness(now))
        scope_valid = bool(relevant) and self.scope.formal_allowlist_configured
        real_validated = self._real_validated[market]
        ready = all(
            (
                configured,
                connected,
                subscribed,
                technical_ready,
                scope_valid,
                rule_authority_valid,
                real_validated,
            )
        )
        reasons: list[str] = []
        if not configured:
            reasons.append("PROVIDER_NOT_CONFIGURED")
        if configured and not technical_ready:
            reasons.append("FEED_NOT_TECHNICALLY_READY")
        if not scope_valid:
            reasons.append("FORMAL_MARKET_SCOPE_NOT_CONFIGURED")
        if not rule_authority_valid:
            reasons.append("MARKET_RULE_AUTHORITY_INVALID")
        if not real_validated:
            reasons.append("REAL_PROVIDER_NOT_VALIDATED")
        return MarketFeedReadinessV2(
            market=market,
            provider=provider,
            configured=configured,
            connected=connected,
            subscribed=subscribed,
            fresh=technical_ready,
            sequence_valid=technical_ready,
            authority_valid=technical_ready,
            scope_valid=scope_valid,
            rule_authority_valid=rule_authority_valid,
            real_provider_validated=real_validated,
            operationally_ready=ready,
            status=(
                ProviderOperationalStatus.OPERATIONAL_PROVIDER_VALIDATED
                if ready
                else ProviderOperationalStatus.CONTRACT_READY_CONFIGURATION_PENDING
            ),
            reason_codes=tuple(reasons),
        )
