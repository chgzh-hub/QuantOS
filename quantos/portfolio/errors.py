"""Sanitized typed failures for portfolio valuation."""

from quantos.portfolio.enums import PortfolioValuationErrorCode


class PortfolioValuationError(ValueError):
    """Fail-safe valuation error without raw object or credential payloads."""

    def __init__(
        self,
        code: PortfolioValuationErrorCode,
        safe_message: str,
        *,
        symbol: str | None = None,
        exchange: str | None = None,
    ) -> None:
        self.code = code
        self.safe_message = safe_message
        self.symbol = symbol
        self.exchange = exchange
        identity = (
            "" if symbol is None else f" [{symbol}{':' + exchange if exchange else ''}]"
        )
        super().__init__(f"{code.value}{identity}: {safe_message}")
