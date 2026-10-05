"""Provider-neutral acquisition boundary. No trading methods or credentials."""

from typing import Protocol, runtime_checkable

from quantos.execution.paper_feed_models import (
    FeedInstrument,
    OperationalPaperBar,
    OperationalPaperQuote,
    PaperMarketDataProviderIdentity,
)


@runtime_checkable
class OperationalPaperMarketDataProvider(Protocol):
    @property
    def identity(self) -> PaperMarketDataProviderIdentity: ...

    @property
    def capabilities(self) -> PaperMarketDataProviderIdentity: ...

    async def connect(self) -> None: ...

    async def disconnect(self) -> None: ...

    async def health(self) -> bool: ...

    async def subscribe(self, instruments: tuple[FeedInstrument, ...]) -> None: ...

    async def unsubscribe(self, instruments: tuple[FeedInstrument, ...]) -> None: ...

    async def get_latest_quote(
        self, instrument: FeedInstrument
    ) -> OperationalPaperQuote | None: ...

    async def get_latest_bar(
        self, instrument: FeedInstrument
    ) -> OperationalPaperBar | None: ...
