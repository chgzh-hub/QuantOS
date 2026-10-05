# M6 Paper Market Feed Authority

Operational Paper market data is a distinct authority class from synthetic
engineering context and future LIVE data. An operational authority must bind a
version, source identity, provenance, exact allowlist hash, typed schema,
timezone-aware timestamp policy, freshness policy, reconnect behavior, and
fail-closed outage behavior.

Synthetic fixtures can validate code but cannot satisfy activation readiness.
Stale, unreachable, schema-invalid, timestamp-invalid, or allowlist-mismatched
data blocks new matching. Reconnect requires authority and freshness
revalidation.

M6-01 defines this contract without configuring a source and performs zero
Provider calls. Current feed readiness is `NOT_CONFIGURED`, which blocks Paper
activation. It does not create or imply a LIVE market-data authority.
