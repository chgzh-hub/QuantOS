# M5 Paper Execution Policy

`PaperExecutionPolicy` is immutable, versioned, `TESTING`, and restricted to `SIMULATION`. It binds venue identity, supported order vocabulary, fill/latency/commission model identities, explicit market-context authority, randomness policy, cancellation semantics, and a deterministic policy hash.

The initial fill, zero-latency, and fixed-commission implementations are `SYNTHETIC_TEST_ONLY`. Their configuration participates in identity. Zero latency and zero commission are engineering fixtures, not production defaults or realistic economic assumptions. An explicit non-zero synthetic commission is supported only to prove commission propagation through BrokerFillEvent, core Trade, and PortfolioAccounting.

Randomness is deterministic by default. A future seeded policy must bind seed, model version, and scenario identity. Global implicit RNG cannot determine an economic result. Environment variables cannot activate PAPER or LIVE.
