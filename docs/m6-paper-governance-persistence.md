# M6 Paper Governance Persistence

M6-01 adds an immutable approval record, append-only approval events, non-active
activation authority records, and dedicated revocation audit provenance.
Approval transitions use row locking, contiguous sequence numbers, exact retry
idempotency, and semantic conflict rejection.

The approval state matrix is:

- `DRAFT → APPROVED | REVOKED`;
- `APPROVED → SUSPENDED | REVOKED | EXPIRED`;
- `SUSPENDED → APPROVED | REVOKED | EXPIRED`;
- `REVOKED` and `EXPIRED` are terminal.

Only an explicit human command with an opaque actor reference, reason, and
timezone-aware effective time may append a transition. Readiness services,
runtime, AI output, environment variables, and successful tests cannot approve.
No real approval is created by M6-01.

Approval binds exact PaperAccount, venue, execution policy, model set, market
authority, runtime policy, and instrument scope hashes. Any mismatch or expiry
denies activation eligibility without rewriting history. Activation records may
be `DRAFT` or `READY_FOR_REVIEW`; domain validation, service logic, and a
database check constraint all reject `ACTIVE` in M6-01.
