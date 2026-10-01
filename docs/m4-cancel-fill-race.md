# M4-05 Cancel/Fill Race Policy

A cancellation request is not a cancelled Order. A broker fill may remain valid until the broker confirms an explicit `cancel_effective_at` boundary. Local request or receipt time must never be substituted for that authority.

A strongly identified fill with execution time at or before the boundary remains eligible for the existing M4-04 fill-to-Trade path. A fill later than the boundary is blocked as `POST_CANCEL_FILL_RECONCILIATION_REQUIRED`; it is not silently applied or discarded. While cancellation is `AMBIGUOUS`, strongly identified fills remain eligible for normal processing because no effective boundary is known.

Partial fills already processed before cancellation remain in the Order, Trade ledger, and portfolio accounting. A quantity-10 Order filled for 3 and then cancelled ends as CANCELLED with filled quantity 3. No cancellation path clears economic facts.

State: `CANCEL_FILL_RACE_FOUNDATION_DEFINED_REAL_BROKER_SEMANTICS_UNVALIDATED`. Real broker timestamp and late-fill semantics remain out of scope until separately authorized.
