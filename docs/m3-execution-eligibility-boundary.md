# M3-06 Execution Eligibility Boundary

`check_execution_eligibility` is a pure machine-risk gate. It accepts a recovered
authorization, its derived event state, the current authority identity, and the
current UTC time. It creates no Order and calls no execution or broker component.

Possible outcomes are:

- `ELIGIBLE`: exact bound authority matches and authorization remains available.
- `REEVALUATION_REQUIRED`: policy, accounting, valuation, market, limit-set, or
  operational authority changed.
- `AUTHORITY_MISMATCH`: order-intent ID or effective-intent hash changed.
- `NOT_AUTHORIZED`, `REVOKED`, `EXPIRED`, or `ALREADY_CONSUMED`: the corresponding
  durable fact prevents handoff.

The authorization binds the original order-intent identity and the effective
semantic intent hash. For `MODIFY`, only the revalidated modified representation
is eligible. Reusing an authorization for another intent is impossible.

One available authorization can transition by one append-only event to consumed,
revoked, or expired. `NOT_AUTHORIZED` cannot become authorized; it requires a new
risk evaluation. Illegal transitions fail closed. Manual governance revocation
requires a typed reason and explicit authority identity.

Even `ELIGIBLE` grants no human, PAPER, or LIVE authorization. Future execution
must separately enforce environment and human controls before any Order exists.
The existing traceability gaps—OrderIntent strategy version, Order risk-decision
link, and Trade upstream link—remain recorded and are not opportunistically
changed in M3-06.
