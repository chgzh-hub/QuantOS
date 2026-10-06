"""Explicit CN/US pre-execution eligibility, separate from financial Risk."""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal, Protocol, Self
from zoneinfo import ZoneInfo

from pydantic import BeforeValidator, Field, model_validator

from quantos.core.models.strategy import Sha256Hex
from quantos.core.time import require_timezone_aware
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.execution.paper_feed_models import FeedInstrument, FeedSealedModel
from quantos.providers.operational_models import OperationalMarket


def _exact(value: object) -> object:
    if isinstance(value, (float, bool)):
        raise ValueError("MARKET_RULE_DECIMAL_INVALID")
    return value


RuleDecimal = Annotated[
    Decimal,
    BeforeValidator(_exact),
    Field(gt=0, allow_inf_nan=False),
]


class MarketRuleErrorCode(StrEnum):
    AUTHORITY_MISSING = "MARKET_RULE_AUTHORITY_MISSING"
    AUTHORITY_MISMATCH = "MARKET_RULE_AUTHORITY_MISMATCH"
    ORDER_TYPE = "MARKET_RULE_ORDER_TYPE_NOT_AUTHORIZED"
    TIF = "MARKET_RULE_TIF_NOT_AUTHORIZED"
    LOT_SIZE = "MARKET_RULE_LOT_SIZE_INVALID"
    TICK_SIZE = "MARKET_RULE_TICK_SIZE_INVALID"
    SESSION_CLOSED = "MARKET_RULE_SESSION_CLOSED"
    LUNCH_BREAK = "CN_MARKET_LUNCH_BREAK_BLOCKED"
    SUSPENDED = "MARKET_RULE_INSTRUMENT_SUSPENDED"
    PRICE_LIMIT_AUTHORITY = "CN_PRICE_LIMIT_AUTHORITY_MISSING"
    EXTENDED_HOURS = "US_EXTENDED_HOURS_NOT_AUTHORIZED"
    FRACTIONAL = "US_FRACTIONAL_SHARES_NOT_AUTHORIZED"


class MarketRuleError(RuntimeError):
    def __init__(self, code: MarketRuleErrorCode) -> None:
        self.code = code
        super().__init__(code.value)


class SessionSegment(FeedSealedModel):
    name: NonEmptyStr
    opens_at: time
    closes_at: time

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.opens_at >= self.closes_at:
            raise ValueError("MARKET_SESSION_SEGMENT_INVALID")
        return self


class MarketSessionPolicy(FeedSealedModel):
    policy_id: NonEmptyStr
    version: NonEmptyStr
    timezone: NonEmptyStr
    segments: tuple[SessionSegment, ...]
    calendar_provider_identity: NonEmptyStr

    @model_validator(mode="after")
    def valid_policy(self) -> Self:
        ZoneInfo(self.timezone)
        if not self.segments:
            raise ValueError("MARKET_SESSION_SEGMENTS_EMPTY")
        ordered = sorted(self.segments, key=lambda item: item.opens_at)
        if any(
            left.closes_at > right.opens_at for left, right in zip(ordered, ordered[1:])
        ):
            raise ValueError("MARKET_SESSION_SEGMENTS_OVERLAP")
        return self


class MarketCalendarProvider(Protocol):
    @property
    def identity(self) -> str: ...

    def is_session_date(self, value: date) -> bool: ...


class CnPriceLimitMode(StrEnum):
    PERCENTAGE_BOUNDS = "PERCENTAGE_BOUNDS"
    NO_DAILY_LIMIT = "NO_DAILY_LIMIT"


class CnPriceLimitRule(FeedSealedModel):
    rule_id: NonEmptyStr
    version: NonEmptyStr
    mode: CnPriceLimitMode
    upper_percent: RuleDecimal | None = None
    lower_percent: RuleDecimal | None = None
    reference_price_authority: NonEmptyStr

    @model_validator(mode="after")
    def values_match_mode(self) -> Self:
        bounded = self.mode is CnPriceLimitMode.PERCENTAGE_BOUNDS
        if bounded != (
            self.upper_percent is not None and self.lower_percent is not None
        ):
            raise ValueError("CN_PRICE_LIMIT_RULE_INCOMPLETE")
        return self


class CnAshareMarketRuleAuthority(FeedSealedModel):
    version: NonEmptyStr
    instrument: FeedInstrument
    exchange: Literal["SSE", "SZSE"]
    instrument_type: NonEmptyStr
    board_segment: NonEmptyStr
    buy_lot_size: Annotated[int, Field(gt=0, strict=True)]
    sell_lot_size: Annotated[int, Field(gt=0, strict=True)]
    tick_size: RuleDecimal
    price_limit_rule: CnPriceLimitRule
    session_policy: MarketSessionPolicy
    order_types: tuple[Literal["LIMIT"], ...] = ("LIMIT",)
    tif: tuple[Literal["DAY"], ...] = ("DAY",)
    market_order_mapping_authorized: Literal[False] = False
    suspension_blocks_matching: Literal[True] = True
    source_reference: NonEmptyStr

    @model_validator(mode="after")
    def exact_instrument_exchange(self) -> Self:
        if self.instrument.exchange != self.exchange:
            raise ValueError("CN_RULE_EXCHANGE_MISMATCH")
        return self


class UsEquityMarketRuleAuthority(FeedSealedModel):
    version: NonEmptyStr
    instrument: FeedInstrument
    market_scope: NonEmptyStr
    asset_class: Literal["US_EQUITY_ETF"] = "US_EQUITY_ETF"
    tick_size: RuleDecimal
    session_policy: MarketSessionPolicy
    order_types: tuple[Literal["MARKET", "LIMIT"], ...] = ("MARKET", "LIMIT")
    tif: tuple[Literal["DAY"], ...] = ("DAY",)
    extended_hours_authorized: Literal[False] = False
    fractional_shares_authorized: Literal[False] = False
    source_reference: NonEmptyStr


class MarketRuleValidationRequest(FeedSealedModel):
    instrument: FeedInstrument
    market: OperationalMarket
    authority_hash: Sha256Hex
    timestamp: UtcDateTime
    order_type: Literal["MARKET", "LIMIT"]
    tif: NonEmptyStr
    quantity: RuleDecimal
    limit_price: RuleDecimal | None = None
    side: Literal["BUY", "SELL"]
    halted: bool
    extended_hours: bool = False

    @model_validator(mode="after")
    def limit_has_price(self) -> Self:
        if (self.order_type == "LIMIT") != (self.limit_price is not None):
            raise ValueError("MARKET_RULE_LIMIT_PRICE_REQUIREMENT")
        return self


class MarketRuleValidationResult(FeedSealedModel):
    eligible: Literal[True] = True
    market: OperationalMarket
    instrument: FeedInstrument
    authority_hash: Sha256Hex
    checked_at: UtcDateTime
    layer: Literal["EXECUTION_ELIGIBILITY_AFTER_RISK_BEFORE_VENUE"] = (
        "EXECUTION_ELIGIBILITY_AFTER_RISK_BEFORE_VENUE"
    )


RuleAuthority = CnAshareMarketRuleAuthority | UsEquityMarketRuleAuthority


class MarketRuleAuthorityRouter:
    """Routes by immutable instrument UUID; symbol parsing is prohibited."""

    def __init__(
        self,
        rules: tuple[RuleAuthority, ...],
        calendars: tuple[MarketCalendarProvider, ...],
    ) -> None:
        self._rules: dict[object, RuleAuthority] = {}
        for rule in rules:
            if rule.instrument.instrument_id in self._rules:
                raise MarketRuleError(MarketRuleErrorCode.AUTHORITY_MISMATCH)
            self._rules[rule.instrument.instrument_id] = rule
        self._calendars = {item.identity: item for item in calendars}

    def authority(self, instrument: FeedInstrument) -> RuleAuthority:
        """Return the exact immutable rule; never infer authority from a symbol."""
        rule = self._rules.get(instrument.instrument_id)
        if rule is None:
            raise MarketRuleError(MarketRuleErrorCode.AUTHORITY_MISSING)
        if rule.instrument != instrument:
            raise MarketRuleError(MarketRuleErrorCode.AUTHORITY_MISMATCH)
        return rule

    def validate(
        self, request: MarketRuleValidationRequest
    ) -> MarketRuleValidationResult:
        request = MarketRuleValidationRequest.model_validate_json(
            request.model_dump_json()
        )
        rule = self.authority(request.instrument)
        expected_market = (
            OperationalMarket.CN
            if isinstance(rule, CnAshareMarketRuleAuthority)
            else OperationalMarket.US
        )
        if (
            request.instrument != rule.instrument
            or request.market is not expected_market
            or request.authority_hash != rule.content_hash
        ):
            raise MarketRuleError(MarketRuleErrorCode.AUTHORITY_MISMATCH)
        if request.halted:
            raise MarketRuleError(MarketRuleErrorCode.SUSPENDED)
        if request.order_type not in rule.order_types:
            raise MarketRuleError(MarketRuleErrorCode.ORDER_TYPE)
        if request.tif not in rule.tif:
            raise MarketRuleError(MarketRuleErrorCode.TIF)
        if isinstance(rule, CnAshareMarketRuleAuthority):
            self._cn_values(rule, request)
        else:
            self._us_values(rule, request)
        self._session(rule.session_policy, request.timestamp)
        return MarketRuleValidationResult(
            market=request.market,
            instrument=request.instrument,
            authority_hash=rule.content_hash,
            checked_at=request.timestamp,
        )

    def _session(self, policy: MarketSessionPolicy, timestamp: datetime) -> None:
        aware = require_timezone_aware(timestamp).astimezone(ZoneInfo(policy.timezone))
        calendar = self._calendars.get(policy.calendar_provider_identity)
        if calendar is None or not calendar.is_session_date(aware.date()):
            raise MarketRuleError(MarketRuleErrorCode.SESSION_CLOSED)
        local_time = aware.time().replace(tzinfo=None)
        if any(
            segment.opens_at <= local_time < segment.closes_at
            for segment in policy.segments
        ):
            return
        first, last = policy.segments[0], policy.segments[-1]
        if first.closes_at <= local_time < last.opens_at and len(policy.segments) > 1:
            raise MarketRuleError(MarketRuleErrorCode.LUNCH_BREAK)
        raise MarketRuleError(MarketRuleErrorCode.SESSION_CLOSED)

    @staticmethod
    def _cn_values(
        rule: CnAshareMarketRuleAuthority,
        request: MarketRuleValidationRequest,
    ) -> None:
        lot = rule.buy_lot_size if request.side == "BUY" else rule.sell_lot_size
        if request.quantity != request.quantity.to_integral_value() or (
            request.quantity % Decimal(lot)
        ):
            raise MarketRuleError(MarketRuleErrorCode.LOT_SIZE)
        if request.limit_price is None:
            raise MarketRuleError(MarketRuleErrorCode.ORDER_TYPE)
        if request.limit_price % rule.tick_size:
            raise MarketRuleError(MarketRuleErrorCode.TICK_SIZE)
        if not rule.price_limit_rule.reference_price_authority:
            raise MarketRuleError(MarketRuleErrorCode.PRICE_LIMIT_AUTHORITY)

    @staticmethod
    def _us_values(
        rule: UsEquityMarketRuleAuthority,
        request: MarketRuleValidationRequest,
    ) -> None:
        if request.extended_hours:
            raise MarketRuleError(MarketRuleErrorCode.EXTENDED_HOURS)
        if request.quantity != request.quantity.to_integral_value():
            raise MarketRuleError(MarketRuleErrorCode.FRACTIONAL)
        if request.limit_price is not None and request.limit_price % rule.tick_size:
            raise MarketRuleError(MarketRuleErrorCode.TICK_SIZE)
