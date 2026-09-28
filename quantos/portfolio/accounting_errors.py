"""Sanitized typed failures for portfolio trade accounting."""

from uuid import UUID

from quantos.portfolio.accounting_enums import PortfolioAccountingErrorCode


class PortfolioAccountingError(ValueError):
    """Fail-safe accounting error without private payload serialization."""

    def __init__(
        self,
        code: PortfolioAccountingErrorCode,
        safe_message: str,
        *,
        trade_id: UUID | None = None,
        symbol: str | None = None,
    ) -> None:
        self.code = code
        self.safe_message = safe_message
        self.trade_id = trade_id
        self.symbol = symbol
        identity = "" if symbol is None else f" [{symbol}]"
        super().__init__(f"{code.value}{identity}: {safe_message}")
