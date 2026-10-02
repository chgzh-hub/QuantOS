# M5-03 Paper Venue and Local Reconciliation

Reconciliation compares durable venue orders/fills with local submission,
BrokerOrderLink, Order status, fill ledger, and Trade evidence. Outcomes include
consistent, missing local submission, local behind venue, venue behind local,
missing local fill, missing venue fill, order-state divergence, session-authority
mismatch, and recovery required.

A missing local submission is recovered through M4 client-order-ID
reconciliation, not another submission. A missing local fill may be re-emitted
with its existing strong identity into M4 FillIngestionService. A local Fill or
Trade with no venue fill is a serious integrity failure: the venue history is not
backfilled or fabricated. Local-behind cases advance only through the normal M4
submission/fill/cancellation services; snapshots are never rewritten directly.

Event replay requires contiguous deterministic session sequences. Equal
timestamps are ordered by sequence. Persisted current state that differs from
event replay fails with `PAPER_VENUE_REPLAY_DIVERGENCE`.

Readiness is named `READY_FOR_ENGINEERING_SIMULATION`; it is intentionally not a
trading authorization. PAPER and LIVE remain disabled, with zero real-broker,
Provider, research, and 2027 access.
