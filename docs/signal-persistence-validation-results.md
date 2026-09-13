# Signal Persistence Validation Results

## Protocol Identity

M1-21 executed hypothesis
`d8bdae09453636f7db2a84232dd44e3fb6406b29ed0983dc1562493e36814b90`
under immutable Validation Protocol
`b3700c3bdca58bde91332107190190a733014652682a5a7c449cfc2c33fe671b`.
The Development Protocol, Development Evaluation, and Foundation Binding hashes
remained unchanged.

## Seal

The pre-existing Seal hash was
`4ce3c1478aa7d00cd0ff1a3736d365537ecbd503846d90e6dc632f4d167b5c40`.
It was verified while the state was `VALIDATION_RESERVED_UNOPENED`, before any
Validation strategy evaluation Bar was consumed.

## Authorization

An immutable version-1 execution authorization was written and reloaded before
the Snapshot was opened for strategy evaluation. Its deterministic hash is
`27ccd9ed167299d6f3e0b02327e29c158749058bbde623ae13007f3e6089203b`.
It binds the exact Protocol, Seal, Snapshot, StrategyVersion, selected candidate,
fixed comparator, benchmark, universe, range, Provider prohibition, Candidate 3
prohibition, and 2027 prohibition. UUID and creation time do not affect its hash.

## Dataset

All facts came offline from immutable Validation Snapshot
`1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6`.
The evaluation interval was `[2018-01-01, 2022-01-01)`; 2017-12 supplied SMA
context only. The Snapshot explicitly binds SPY 2021-12-17 cash-dividend
canonical v2, hash
`0b44401739408c82d7dded112a88c4ff553b7326ce444ff6db7c85ce3ed20ec1`.

## Run Matrix

The formal matrix contained three selected-candidate runs, three fixed-comparator
runs, and three economic-context benchmark runs. The same complete nine-run
matrix was replayed once. Every run had independent 10,000 USD capital; there was
no cross-symbol capital sharing. Candidate 3 ran zero times.

## Selected Candidate

`confirmation_bars=2`, parameter hash
`1670aeeb9e883eec41cc3e3068bfee4f21619f32c5f726d4aff7e30da0a92379`,
was the sole `SELECTED_CANDIDATE`.

## Fixed Comparator

`confirmation_bars=1`, parameter hash
`64b40d9f0691caf173489f956f251839ec0ae44e0ce2019340a0f8c325f5fa8b`,
was only the `FIXED_BASELINE_COMPARATOR`. It did not reopen candidate selection.

## Mechanism Results

Displayed values are rounded for readability. The immutable Artifact retains and
uses full Decimal precision.

| Instrument | Role | Transitions | Short cycles | Short ratio | Round trips | Avg hold | Turnover | Cost | Time invested | Avg deployment |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| SPY | FIXED_BASELINE_COMPARATOR | 246 | 77 | 0.631148 | 122 | 5.049180 | 240.863424 | 3731.326745 | 0.618056 | 0.608183 |
| SPY | SELECTED_CANDIDATE | 149 | 32 | 0.432432 | 74 | 8.567568 | 145.739274 | 2261.797858 | 0.634921 | 0.623905 |
| QQQ | FIXED_BASELINE_COMPARATOR | 248 | 78 | 0.629032 | 124 | 5.024194 | 245.177990 | 3871.200778 | 0.618056 | 0.610642 |
| QQQ | SELECTED_CANDIDATE | 148 | 29 | 0.397260 | 73 | 8.726027 | 144.878694 | 2675.623041 | 0.637897 | 0.632019 |
| IWM | FIXED_BASELINE_COMPARATOR | 246 | 79 | 0.642276 | 123 | 4.577236 | 243.544759 | 3578.029512 | 0.558532 | 0.553343 |
| IWM | SELECTED_CANDIDATE | 146 | 26 | 0.361111 | 72 | 7.763889 | 142.552904 | 2174.936575 | 0.560516 | 0.555015 |

## Economic Results

| Instrument | Role | Return | CAGR | Max DD | Volatility | Sharpe | Dividend | Ending equity |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| SPY | FIXED_BASELINE_COMPARATOR | 0.043004 | 0.010596 | -0.135736 | 0.114414 | 0.149318 | 466.898586 | 10430.041841 |
| SPY | SELECTED_CANDIDATE | 0.001687 | 0.000422 | -0.171941 | 0.112845 | 0.060450 | 520.751094 | 10016.873236 |
| QQQ | FIXED_BASELINE_COMPARATOR | 0.099631 | 0.024061 | -0.234549 | 0.144185 | 0.237029 | 183.309000 | 10996.308222 |
| QQQ | SELECTED_CANDIDATE | 0.457390 | 0.098877 | -0.191634 | 0.145174 | 0.722211 | 229.598120 | 14573.895079 |
| IWM | FIXED_BASELINE_COMPARATOR | -0.043168 | -0.010986 | -0.260798 | 0.155972 | 0.007380 | 169.388972 | 9568.319460 |
| IWM | SELECTED_CANDIDATE | 0.000329 | 0.000082 | -0.263289 | 0.151685 | 0.076811 | 209.558466 | 10003.291891 |
| SPY | BENCHMARK | 0.814353 | 0.160828 | -0.320216 | 0.196478 | 0.857803 | 796.499604 | 18143.529356 |
| QQQ | BENCHMARK | 1.512800 | 0.259432 | -0.280845 | 0.240081 | 1.081463 | 398.051160 | 25128.003409 |
| IWM | BENCHMARK | 0.488041 | 0.104618 | -0.398520 | 0.249402 | 0.524828 | 518.249216 | 14880.414526 |

These economic observations are `DESCRIPTIVE_ONLY` and did not alter the
mechanism decision.

## Per-Instrument Support

The deltas below are selected Candidate 2 minus fixed Comparator 1.

| Instrument | Δ transitions | Δ short ratio | Δ turnover | Δ cost | All four non-increase checks | Decision |
|---|---:|---:|---:|---:|---|---|
| SPY | -97 | -0.198715 | -95.124151 | -1469.528887 | true | VALIDATION_MECHANISM_DIRECTION_SUPPORTED |
| QQQ | -100 | -0.231772 | -100.299296 | -1195.577737 | true | VALIDATION_MECHANISM_DIRECTION_SUPPORTED |
| IWM | -100 | -0.281165 | -100.991855 | -1403.092937 | true | VALIDATION_MECHANISM_DIRECTION_SUPPORTED |

## Final Validation Decision

Supported count was 3 of 3, so the only preregistered decision is
`MECHANISM_CONFIRMED`.

Signal Persistence 的预注册机制方向在 2018–2021 independent Validation 上得到确认。

This is a mechanism finding, not strategy approval or evidence of future profit.

## Benchmark Context

The fully invested buy-and-hold benchmark supplied economic context only. Its
return, drawdown, volatility, and Sharpe did not participate in mechanism
confirmation.

## Development vs Validation

Candidate 2 reduced all four preregistered mechanism measures relative to the
same-instrument fixed comparator on all three Development instruments and all
three Validation instruments. This consistency did not trigger parameter
changes, combined 2010-2021 optimization, or a new candidate search.

## Candidate 3 Not Executed

Candidate 3 remained `NOT_AUTHORIZED_FOR_VALIDATION`. Formal runs: 0. Replay
runs: 0. It was not used as a rescue candidate.

## Validation Is Now Observed

The immutable evaluation has ID `e245364a-8a39-5bdc-8521-d4ba2216fb71` and hash
`04fe8945ed598d6db52f2f7171528f7036c39a2c3d2100ac8ec7b7a72a450b6d`.
The state is `OBSERVED_FOR_SIGNAL_PERSISTENCE_VALIDATION`. The 2018-2021 interval
must never again be described as unseen Validation for this hypothesis. The full
replay produced the same evaluation hash and has replay hash
`43b1836395ea3b851de82cc7950bbed0354fb0b32ed9a7407735b1698046edf2`;
it did not create a second logical observation.

## 2027 Untouched

Local 2027 price metadata remained zero before and after execution. Provider
calls were zero, and 2027 remains `NOT_FETCHED / NOT_OBSERVED` as a potential
future strict-holdout candidate only.

## Limitations

This deterministic three-instrument result tests a narrow, preregistered signal
persistence mechanism. It is not statistical proof, an investment recommendation,
a profitability guarantee, Strategy Approval, PAPER/LIVE authorization, or
permission to access 2027. Costs are modeled assumptions; taxes, market impact,
borrow, leverage, and portfolio allocation were outside the protocol. M1-22 may
only synthesize Development and Validation evidence and review readiness for a
separate future protocol.
