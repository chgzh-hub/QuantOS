# M3-06 Risk Authorization Ledger

M3-06 introduces a durable, append-only machine-risk authorization boundary. An
in-memory `PASS` is not execution authority. The only future handoff authority is
an immutable `RiskAuthorizationRecord` linked to a persisted evaluation and audit.

## Durable records

The PostgreSQL ledger keeps four separate record types:

- `risk_evaluations` stores the versioned calculation result and all bound hashes.
- `risk_audit_records` stores ordered rules, outcomes, reason codes, limit
  provenance, modification proposals, and sanitized exception identities.
- `risk_authorizations` stores the immutable authorization fact and exact effective
  intent binding.
- `risk_authorization_events` appends consumption, revocation, or expiry facts.

Evaluation, audit, and authorization are written in one SQLAlchemy transaction.
Foreign keys and uniqueness constraints prevent orphan rows and duplicate semantic
authorizations. Exact retries recover the same bundle. A conflicting active
authority for the same `order_intent_id` fails closed.

## Decision mapping

- `PASS` becomes `AUTHORIZED` only after the complete bundle is durable.
- `MODIFY` becomes `AUTHORIZED` only after M3-05 revalidation and binds the
  effective modified intent hash, representation, and modification provenance.
- `REJECT` becomes `NOT_AUTHORIZED`; its evaluation and audit remain queryable.

`AUTHORIZED` means only `ELIGIBLE_FOR_FUTURE_EXECUTION_HANDOFF`. It does not mean
human approval, PAPER approval, LIVE approval, or that an Order may be created now.

## Single-use and recovery

Consumption uses a PostgreSQL row lock and one append-only event, so competing
consumers cannot both win. Restart recovery reconstructs evaluation, audit,
authorization, event history, and current eligibility directly from PostgreSQL; it
does not rerun the historical RiskEngine. A pre-commit failure rolls back the whole
bundle, while a retry after post-commit acknowledgement loss returns the existing
semantic bundle.

Expiry is controlled only by immutable authorization policy. M3-06 defines no
production TTL; fixed TTL is available solely in `SYNTHETIC_TEST_ONLY` fixtures.
The kill-switch revocation policy remains explicitly unresolved rather than being
invented here.

## Scope boundary

M3-06 creates no production OrderIntent, RiskDecision, Order, Trade, strategy
approval, PAPER/LIVE action, Broker call, Provider call, or research access. It
does not access 2027. M3-07 is not executed by this milestone.
