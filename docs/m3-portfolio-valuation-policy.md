# M3 Portfolio Valuation Policy

M3-02 separates valuation facts from trading policy. A valuation policy selects
approved mark and currency semantics; it does not approve risk, submit an order, or
activate paper/live trading.

## Frozen TESTING policy

The immutable policy includes UUID, semantic version, lifecycle status, valuation
currency, mark selection rule, optional explicit mark maximum age, missing/stale mark
handling, zero-equity handling, UTC creation time, and a canonical SHA-256 hash.

The frozen policy is:

- lifecycle: `TESTING`
- valuation currency: `USD` for the current engineering scope
- mark selection: `APPROVED_CONTEXT`
- maximum mark age: unspecified
- missing mark: fail closed
- future mark: fail closed
- stale state without explicit age policy: `STALE_POLICY_UNSPECIFIED`
- zero equity: ratios and weights undefined
- Policy Hash: `c06151ab54da487779ea7f6f440ce1c8d29e147406292dc79b5554552411a5da`

No default stale seconds, haircut, liquidity discount, safety buffer, FX rate, or
rounding rule is introduced. A caller may create a separate TESTING policy with an
explicit maximum mark age; a mark exceeding that authority fails closed.

## Typed failure taxonomy

The foundation includes typed failures for missing/future/stale marks, duplicate
position state, zero-equity ratio undefined state, missing FX context, mark conflict,
invalid position state, policy mismatch, cash-state mismatch, ambiguous instrument
identity, and a valuation timestamp before its source snapshot.

Mark conflict and source unrealized-PnL inconsistency are normally explicit audit
statuses because the approved mark may legitimately be newer than the Position's
source mark. Missing identity, missing/future mark, invalid source state, duplicate
state, unauthorized currency aggregation, and policy mismatch are fail-safe errors.

Error messages contain only typed code, safe description, and optional
symbol/exchange identity. Raw object payloads and secrets are not logged.

## Scope boundaries

- Portfolio state is internal QuantOS state, not Broker truth.
- EventBus is not a persistence source of truth and no automatic event is published.
- Existing PortfolioSnapshot persistence remains unchanged; no migration was added.
- State transition, Trade application, average-cost mutation, commission accounting,
  and duplicate-Trade protection are deferred to M3-03.
- Provider calls, production trading objects, paper/live actions, and 2027 access are
  prohibited and recorded as zero.
