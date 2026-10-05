# M6-02 Explicit Instrument Allowlist

There is no formal activation instrument universe yet. No SPY, QQQ, IWM or other
real instrument has been chosen. Test symbols/UUIDs are TEST_ONLY and are not
current activation configuration.

`PaperInstrumentAllowlist` binds an immutable ID/version, exact UUID/symbol/exchange
tuples, status, TEST_ONLY/PAPER environment, effective window, explicit operator
reference, internal venue, execution policy and model hashes. Separate symbol
and exchange lists must never be treated as an authorized Cartesian product.

Statuses: DRAFT, READY_FOR_REVIEW, APPROVED_FOR_SCOPE_CONFIGURATION, SUSPENDED,
REVOKED. Scope configuration approval is not human trading approval. Approved
scope must be nonempty; invalid windows, duplicates and ambiguous IDs fail.

Scope is never derived automatically from research, a strategy universe or
provider capabilities. Supported provider instruments are capability facts only.
Subscriptions must be a subset of approved scope. The current service subscribes
exactly the explicit allowlist and never subscribes to all markets.

The validator checks instrument/exchange, MARKET or LIMIT, DAY, internal durable
venue, policy, model, authority, effective window, environment and provider
capabilities. GTC, external venue and automatic CLOSE_POSITIONS remain excluded.

Scope versions are append-only. Saving another version for the same scope ID
invalidates older bound versions on subsequent durable lookup; timestamp ties
fail closed rather than choose authority arbitrarily. A changed scope requires
explicit new feed-authority binding and session, not mutation of an open session.

Future inputs required: operator-selected instrument UUID/symbol/exchange pairs,
version/effective window, policy/model/venue bindings and appropriate scope
configuration authority. Do not send credentials in chat, artifacts or Git.
