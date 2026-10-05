# M6-02 Feed Recovery and Outage

Health asks whether the process-owned provider connection responds. Readiness
also requires valid authority, durable scope, fresh subscribed facts, sequence
continuity, schemas and explicit policy. CONNECTED is never sufficient.

States are DISCONNECTED, CONNECTING, CONNECTED, DEGRADED, RECONNECTING, FAILED
and CLOSED. Stale or invalid input blocks subsequent market-dependent actions.
Outage does not cancel, expire, fill or delete durable orders; the feed service
has no economic mutation dependency.

Reconnect validates exact provider identity/capabilities, authority, current
scope, subscription and numerical outage policy. Every subscribed instrument
needs fresh post-reconnect data. Receiving one instrument cannot unlock another
instrument's old context. Duplicate messages cannot clear the fresh-data latch.

Session and normalized audit facts are persisted in PostgreSQL, atomically with
revision compare-and-swap and a chained session hash. Configuration versions are
immutable; conflicting identity/version saves fail. Database created_at is
operational storage time, never a replacement for event time.

Restart reloads configuration and the audit chain, restores dedup/sequence facts,
and produces a hash-bound recovery plan. The ephemeral connection latch stays
false even if the stored session said CONNECTED/READY. No automatic reconnect,
strategy callback, matching, order cancellation or accounting action is run.
Sequence gaps remain RECOVERY_REQUIRED. An audit commit failure or ambiguous
commit acknowledgement requires durable inspection before continuing.

Migration 0020 creates only allowlist, feed-session and feed-audit tables.
Roundtrip downgrade is tested only in disposable databases. Development receives
non-destructive upgrade only. Existing M6-01 governance and economic facts remain
untouched.
