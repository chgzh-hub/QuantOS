# M3-07 Portfolio/Risk Reconciliation

Reconciliation compares authority; it does not rerun RiskRules. It binds durable
and current accounting state hashes, valuation identity, RiskContext accounting
and valuation hashes, authorization-bound hashes, effective policy hash, and
operational-state hash.

The typed outcomes include CONSISTENT, LEDGER_INCOMPLETE, portfolio/valuation/
policy/operational mismatch, replay/rebuild divergence, and RECOVERY_BLOCKED.
Only CONSISTENT can produce a future handoff-eligible recovery result. Every
uncertain or stale outcome includes `BLOCK_EXECUTION`; authority changes require
normal RiskEngine reevaluation or an explicitly governed typed action.

The immutable TESTING-only recovery policy never edits historical decisions.
Valuation mismatch may request deterministic rebuild, but the old authorization
remains stale. Corruption and replay divergence require manual review. The
kill-switch revocation policy remains
`KILL_SWITCH_AUTHORIZATION_REVOCATION_POLICY_UNRESOLVED`; M3-07 does not silently
resolve it. Reconciliation is internal QuantOS authority reconciliation, not
Broker account reconciliation.
