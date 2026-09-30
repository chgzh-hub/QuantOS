# M4 Submission Reconciliation

Acknowledgement loss is resolved by looking up the same deterministic `client_order_id`; it is never resolved by blind resubmission. FOUND_ACCEPTED creates the broker link and transitions the Order to SUBMITTED. FOUND_REJECTED transitions it to REJECTED. A policy-qualified strong NOT_FOUND prepares an explicit safe retry. UNKNOWN remains AMBIGUOUS.

Recovery scans PENDING and AMBIGUOUS records; no background worker is introduced. Replay validates event order, request hashes, full record snapshots, broker links, and local Order consistency. Local replay never replays broker side effects. Typed, sanitized reason codes are authoritative; raw broker errors are not stored or returned. Real broker identity and connectivity remain unvalidated and out of scope.
