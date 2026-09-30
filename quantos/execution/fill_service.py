"""Application boundary for atomic broker fill ingestion."""

from quantos.execution.broker_fill import (
    BrokerFillEvent,
    BrokerFillPolicy,
    FillIdentityPolicy,
    FillProcessingResult,
)
from quantos.persistence.repositories.broker_fill import SQLAlchemyFillTradeRepository
from quantos.portfolio.accounting_models import (
    AccountingInstrumentIdentity,
    PortfolioAccountingState,
    TradeAccountingPolicy,
)


class FillIngestionService:
    def __init__(self, repository: SQLAlchemyFillTradeRepository) -> None:
        self._repository = repository

    async def ingest(
        self,
        *,
        fill: BrokerFillEvent,
        fill_policy: BrokerFillPolicy,
        identity_policy: FillIdentityPolicy,
        prior_state: PortfolioAccountingState,
        instrument: AccountingInstrumentIdentity,
        accounting_policy: TradeAccountingPolicy,
    ) -> FillProcessingResult:
        return await self._repository.process(
            fill=fill,
            fill_policy=fill_policy,
            identity_policy=identity_policy,
            prior_state=prior_state,
            instrument=instrument,
            accounting_policy=accounting_policy,
        )
