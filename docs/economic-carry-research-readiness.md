# Economic Carry Research Readiness

## Exact Ledger identity

The fifth item loaded from the authoritative M1-16 Ledger is:

- Name/mechanism: `Economic Carry`
- Hash: `5d0c3dfb7037f001ee7279428bb102716467b168f8cf087a4bfbc93d01791749`
- Status: `PROPOSED`
- Priority/order: `5`
- Ledger hash:
  `5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb`

## Original statement

Holding continuity may increase incidental dividend entitlement, but economic
carry should remain an accounting outcome rather than a return-optimization
target.

## Original mechanism description

The exact Ledger mechanism text is `Economic Carry`. It must not be expanded by
name into a dividend-yield filter, high-dividend portfolio, dividend-capture
strategy, cash yield, interest-rate carry, overnight carry, financing carry, or
futures-roll mechanism.

## Original falsifiable prediction

On predeclared independent data, a continuity-only variant increases entitlement
continuity without any post hoc ex-date targeting; no increase in continuity
falsifies the mechanism claim.

## Independence and baseline

H5 must remain independent from Signal Persistence, Holding Constraint,
Exposure Control, and Turnover Control. It does not inherit confirmation bars,
minimum holding bars, nonzero OFF exposure, or a 25 bps hysteresis band. No
combination strategy is authorized.

The readiness baseline is `simple_trend_filter_target_percent@1.0.0`. Its source
is the M1-16 experiment template fixed variable stating that baseline
SimpleTrendFilterTargetPercent behavior remains fixed except for the one
declared mechanism.

## Readiness questions

| Question | Answer | Readiness implication |
|---|---|---|
| Unique changed dimension | Unresolved; “continuity-only” is a direction, not an executable variable | blocks protocol freeze |
| Controlled layer | Unresolved between signal, target, portfolio, execution, and accounting | blocks protocol freeze |
| Economic source | Incidental dividend entitlement from holding continuity | resolved from Ledger |
| Corporate-action data | Authoritative frozen corporate-action facts are required | resolved from Ledger |
| Target exposure change | Not defined; baseline target is fixed but continuity effects are unspecified | unresolved |
| Entry change | Not defined | unresolved |
| Exit change | Suppression/release/cancellation semantics are not defined | unresolved |
| Holding period | No counter, start point, duration, or release rule is defined | unresolved |
| Return/price/cash-flow/cost dependence | Optimization is prohibited, but allowed runtime inputs are unspecified | unresolved |
| Portfolio-state dependence | Position or entitlement-state access is not defined | unresolved |
| Future information | Future corporate actions and ex-date targeting are prohibited | resolved prohibition |
| Look-ahead prevention | The principle is clear, but executable point-in-time enforcement is absent | unresolved |
| H1–H4 independence | Required | resolved |
| Existing data/accounting | Snapshots contain frozen corporate actions and Accounting v1 supports dividend facts | data support exists |
| Remaining ambiguity | Critical layer and state-transition semantics remain | blocks protocol freeze |

Existing data and accounting can represent dividend entitlements, but that does
not supply the missing strategy behavior. M1-40 therefore does not invent a
runtime, threshold, yield cutoff, holding period, rebalance interval, or any
candidate value.

## Dataset governance

The potential Development Snapshot
`9d6fb8c1a13b7e4c8785ec3da1e75d2ec6d35dddf676020a3d2a7fcf6dba0f60`
is `MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET`. Its 2010–2017 interval has been
observed by H1, H2, H3, and H4 Development.

The potential Validation Snapshot
`1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6`
is `MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET`. Its 2018–2021 interval has
been observed by H1, H2, and H4 Validation; H3 Validation was not executed.

Neither dataset is globally unseen, and H5 has not executed on either.

## Existing period status

- 2025: `EVALUATED / STRICT_HOLDOUT_CONSUMED`
- 2026: `CONTAMINATED / PARTIALLY_EVALUATED`
- 2027: `NOT_FETCHED / NOT_OBSERVED`

M1-40 makes no Provider request, price read, Snapshot, Strategy run, Benchmark
run, Backtest, Replay, Metrics calculation, StrategyVersion, candidate choice,
or approval.

## Readiness decision

`NOT_READY`

The Ledger gives an exact economic motivation, evidence source, data requirement,
anti-look-ahead direction, and falsifiable prediction, but not an executable
single changed dimension or state machine. Development Protocol Freeze is not
authorized.

The required next step is:

`Hypothesis 5 Semantic Resolution & Readiness Amendment`

The local immutable Artifact is
`data/parquet/research/m1-40/economic_carry_readiness.json`. Its deterministic
readiness hash is
`9d48ed42ca63a29548503708b7283e94d1ce2a55fa23db9236c58ad977b96010`.

Reload, identity
conflict, deterministic hashing, and tamper detection fail closed.
