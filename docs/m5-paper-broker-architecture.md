# M5 Paper Broker Architecture

M5-01 establishes a deterministic, in-memory external-venue simulator under `ExecutionEnvironment.SIMULATION`. It does not activate PAPER or LIVE. `PaperBrokerAdapter` implements the M4 broker-neutral submission contract and exposes venue-side cancellation facts without mutating QuantOS domain state.

The only permitted economic path remains:

`RiskAuthorization → ExecutionEngine → core Order → BrokerAdapter → BrokerFillEvent → core Trade → PortfolioAccountingEngine`.

There is no PaperRiskEngine, PaperExecutionEngine, PaperOrder, PaperTrade, or PaperPortfolioAccountingEngine. Venue-side state is explicitly separate from core Order state and is not restart-safe in M5-01. Persistence tables and migrations are intentionally absent.

PaperVenueIdentity is immutable, versioned, and restricted to engineering simulation. PaperAccount is an opaque identity only; it contains no credential or balance and is never cash authority. Real broker calls, accounts, and credentials remain absent.
