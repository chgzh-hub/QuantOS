# M5-03 Paper Venue Restart Recovery

Recovery is inspect-first. `PaperVenueRecoveryService` reloads session, orders,
fills, and events; validates integrity; performs deterministic replay; compares
local and venue facts; and emits an immutable recovery plan and readiness result.
It never automatically resubmits an unknown order or repeats an ambiguous cancel.

Safe automatic actions are limited to:

- reload durable state;
- replay a derived venue snapshot;
- re-emit an already persisted strong fill through M4 FillIngestionService.

Fabricating fills, rewriting venue history, resubmitting unknown orders, and
recancelling ambiguous orders are forbidden. Re-emission keeps the original
adapter, broker-order, and broker-fill strong identity, so M4 idempotency prevents
duplicate Trade and accounting effects.

The restart integration test persists a quantity-10 order and a fill of 3,
destroys and recreates the adapter/repository, then continues with fills of 4 and
3. Venue state, local lifecycle, three Trades, and cumulative accounting remain
consistent.
