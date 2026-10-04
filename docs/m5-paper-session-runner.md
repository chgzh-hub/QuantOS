# M5-05 Paper Session Runner

`PaperSessionRunner` executes explicit synthetic engineering actions through the
runtime coordinator and its typed formal-service dispatcher. A `PaperSessionRunSpec`
binds runtime policy, priority policy, venue/account/session authorities, model
authorities, deterministic clock, and the full action sequence.

The runner covers session transitions, multi-order submission orchestration,
context ingestion, matching requests, partial/full fill availability,
cancellation, and close orchestration. Economic effects remain the responsibility
of the existing M4/M5 services behind the dispatcher.

Identical specifications produce identical runtime/event/result identities,
venue/fill/Trade provenance hashes, final accounting hash, and order states.
Changing an economic input changes the RunSpec and result provenance. Replay
verifies the durable history and never invokes the dispatcher again.

The runner uses synthetic authorized fixtures only. It accesses no Provider,
research dataset, real broker, credentials, or 2027 data.
