# M4 Broker Adapter

M4-03 freezes a broker-neutral `BrokerAdapter` contract with `submit_order`, `get_order_status`, and a deliberately unimplemented `cancel_order` boundary. Only the deterministic in-memory fake adapter is authorized. It performs no network I/O and accepts no credentials. PAPER and LIVE authority remain blocked.

`BrokerSubmissionRequest` is immutable and binds the Order, execution attempt/request, authorization, economics, adapter identity, policy, and deterministic `client_order_id`. Adapter version and identity are hashed, so a future adapter change cannot silently inherit old authority. Broker order IDs are opaque application-link values and never replace the core Order ID.
