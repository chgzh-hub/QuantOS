# M5-03 Durable Paper Venue State

The durable Paper venue is simulated external-venue truth. It is deliberately
separate from QuantOS core economic truth: core Order, Trade, and
PortfolioAccounting remain authoritative only through the existing M4 services.

Four PostgreSQL tables store the minimum venue facts: immutable session
authority, venue order snapshots, append-only venue fills, and append-only venue
events. They use the existing SQLAlchemy/PostgreSQL stack. No broker account,
credential, token, password, or API key is stored.

`DurablePaperBrokerAdapter` implements the broker-neutral submission and lookup
boundary against this repository. Venue writes and local execution writes remain
logically separate transactions even though both use PostgreSQL. A venue fact
therefore never directly changes a local Order, creates a Trade, or updates cash,
positions, PnL, or commission.

The environment remains `SIMULATION`. Creating durable venue state does not
activate PAPER or LIVE.
