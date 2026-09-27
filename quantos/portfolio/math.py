"""Pure Decimal portfolio calculations retained as small compatibility helpers."""

from decimal import Decimal

from quantos.core.models import PortfolioSnapshot, Position
from quantos.core.models.base import DomainModel

ZERO = Decimal("0")


class PortfolioMathError(ValueError):
    """Raised when a requested financial ratio is explicitly undefined."""


class PositionWeight(DomainModel):
    symbol: str
    market_value: Decimal
    weight: Decimal


class PortfolioMathSummary(DomainModel):
    cash: Decimal
    market_value: Decimal
    equity: Decimal
    gross_exposure: Decimal
    net_exposure: Decimal
    position_weights: tuple[PositionWeight, ...]


def position_market_value(position: Position) -> Decimal:
    return position.quantity * position.market_price


def market_value(positions: tuple[Position, ...]) -> Decimal:
    return sum((position_market_value(item) for item in positions), start=ZERO)


def gross_exposure(positions: tuple[Position, ...]) -> Decimal:
    return sum((abs(position_market_value(item)) for item in positions), start=ZERO)


def net_exposure(positions: tuple[Position, ...]) -> Decimal:
    return market_value(positions)


def portfolio_equity(*, cash: Decimal, positions: tuple[Position, ...]) -> Decimal:
    return cash + market_value(positions)


def position_weight(position: Position, *, equity: Decimal) -> Decimal:
    if equity == ZERO:
        raise PortfolioMathError("position weight is undefined when equity is zero")
    return position_market_value(position) / equity


def value_portfolio(snapshot: PortfolioSnapshot) -> PortfolioMathSummary:
    """Return legacy mark-in-position math; M3-02 uses approved market context."""

    calculated_market_value = market_value(snapshot.positions)
    calculated_equity = snapshot.cash + calculated_market_value
    if calculated_equity == ZERO and snapshot.positions:
        raise PortfolioMathError(
            "position weights are undefined for a zero-equity portfolio"
        )
    weights = (
        ()
        if not snapshot.positions
        else tuple(
            PositionWeight(
                symbol=item.symbol,
                market_value=position_market_value(item),
                weight=position_weight(item, equity=calculated_equity),
            )
            for item in snapshot.positions
        )
    )
    return PortfolioMathSummary(
        cash=snapshot.cash,
        market_value=calculated_market_value,
        equity=calculated_equity,
        gross_exposure=gross_exposure(snapshot.positions),
        net_exposure=net_exposure(snapshot.positions),
        position_weights=weights,
    )
