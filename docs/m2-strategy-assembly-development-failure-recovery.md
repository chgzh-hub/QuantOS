# M2-05R Strategy Assembly Development Failure Recovery

## Status

M2-05 is `FAIL-CLOSED`. M2-05R records governance evidence only. It does not
execute Strategy Assembly Development, replay, Validation, Provider access, or
2027 access, and it creates no recovery authorization.

The failed attempt is classified as:

`ASSEMBLY_DEVELOPMENT_EXPOSURE_UNCERTAIN`

The logical observation state is:

`ASSEMBLY_DEVELOPMENT_ATTEMPT_EXPOSED`

The same Development dataset is therefore:

`NOT_ELIGIBLE_FOR_CLEAN_RETRY`

## Frozen Authority

The failed attempt binds the immutable M2 authority chain:

- M1 to M2 handoff
- M2-01 architecture decision and semantic specification
- M2-02 original Development protocol
- M2-03 blocked attempt
- M2-04 redundancy amendment and effective protocol
- M2-05 code provenance
- `simple_trend_filter_assembled_target_percent@1.0.0`
- the existing `TESTING` StrategyVersion and StrategySpecification

The original uncommitted M2-05 implementation is preserved by exact file
SHA-256 values, file sizes, the tracked Git diff hash, and the previously
captured workspace diff identity. M2-05R does not alter those files.

## Root-Cause Evidence Boundary

The formal command emitted only:

```json
{"status": "failed", "error_type": "TypeError"}
```

The original `main` exception handler retained the exception class but did not
retain the exception message, traceback, source frame, function, line, or
operand types. Consequently:

- exception type: `TypeError`
- exact message: `NOT_CAPTURED`
- exact failure location: `NOT_CAPTURED_HISTORICALLY_UNAVAILABLE`
- stack identity: `STACK_NOT_CAPTURED`
- failure stage: `UNKNOWN`

The known catch-handler location is not misrepresented as the TypeError source.
The deterministic failure-envelope hash binds the captured generic output,
handler location, and frozen script hash; it is not a reconstructed stack hash.
M2-05R does not rerun formal inputs, inspect RAM, attach a debugger, infer
values from hashes, or reconstruct hidden results.

## Exposure Boundary

Static program-flow evidence proves that `_build_streams` completed for SPY,
QQQ, and IWM across C0-C4 before the durable Strategy identity was created.
The existing Strategy therefore proves the following for all 15 combinations:

| Instrument | Configurations | Recorded state | Proven minimum |
| --- | --- | --- | --- |
| SPY / ARCX | C0-C4 | `UNKNOWN` | `STATE_PATH_COMPUTED` |
| QQQ / XNAS | C0-C4 | `UNKNOWN` | `STATE_PATH_COMPUTED` |
| IWM / ARCX | C0-C4 | `UNKNOWN` | `STATE_PATH_COMPUTED` |

`UNKNOWN` is intentional. It records that the terminal stage of each formal
combination cannot be established from the surviving evidence. It does not
erase the proven state-path lower bound.

The following facts are proven:

- Development bars were opened and loaded.
- visible SMA5 values were calculated.
- raw regime and H4 paths were calculated.
- H1 and H2 state transitions were evaluated where enabled.
- final strategy states and target sequences were calculated.
- state-path integrity diagnostics were calculated.

The surviving evidence cannot prove whether execution/position paths, result
objects, metrics, economic metrics, redundancy diagnostics, selection, or an
in-memory Evaluation object had already formed. Durable Evaluation and Replay
artifacts are absent, but absence of those artifacts is not proof of absence of
in-memory computation.

## Observation Rules

M2-05R permanently records:

```text
No DB persistence
!=
No result-bearing computation
```

and:

```text
No Evaluation artifact
!=
No Development observation
```

The scoped database audit confirms one Strategy, one StrategyVersion, and one
StrategySpecification were created, while Approval, BacktestRun,
BacktestMetrics, and BacktestArtifact deltas for that StrategyVersion are zero.
Whether a transaction temporarily wrote then rolled back or aborted remains
`UNKNOWN` because no baseline transaction counters were frozen.

## Result Visibility

No concrete result values appeared in stdout, stderr, traceback, identified
temporary files, Codex inspection, or shell output. Log value exposure remains
`UNKNOWN` because complete negative log evidence is unavailable. Temporary
database writes and result-bearing in-memory objects also remain `UNKNOWN`.

This uncertainty is why the attempt cannot be classified as state-path-only.
No result was recovered, and the formal result state remains `UNRECOVERED`.

## Engineering and Recovery Decision

The engineering root cause is `UNRESOLVED_ENGINEERING_DEFECT`. Without the
original message or stack, it is not possible to prove whether a future fix
would change runtime semantics, diagnostics, result computation, C0-C4,
selection logic, or redundancy criteria. Each dimension is therefore
`UNDETERMINED`, and scientific-protocol integrity is recorded as
`SCIENTIFIC_PROTOCOL_CHANGE_STATUS_UNDETERMINED`.

No `StrategyAssemblyDevelopmentRecoveryEligibility` artifact exists. No
controlled recovery or execution authorization is granted. The existing
Strategy, StrategyVersion, and StrategySpecification remain present; the
StrategyVersion remains `TESTING` and is marked by governance provenance as
`FAILED_DEVELOPMENT_ATTEMPT_PROVENANCE`.

Any future work must first synthesize the failed Development exposure or create
a newly preregistered research design. It must not call a same-dataset rerun a
clean Development observation.

## Protections and Zero-Execution Gate

M2-05R records and verifies:

- Strategy runs: 0
- Backtests: 0
- Metrics: 0
- Replay runs: 0
- Provider calls: 0
- Snapshot delta: 0
- production side effects: 0
- Approval delta: 0
- Validation strategy runs and performance access: 0
- 2027 access: 0

H3 and H5 remain excluded. H1, H2, H4, C0-C4, architecture order, parameters,
and redundancy thresholds remain unchanged. The 2018-2021 Validation range is
not accessed. 2027 remains `NOT_FETCHED / NOT_OBSERVED` and cannot be used to
repair the M2-05 engineering failure.

## Immutable Artifacts

M2-05R stores three deterministic, reloadable, tamper-detectable artifacts:

1. `StrategyAssemblyDevelopmentFailedAttempt`
2. `StrategyAssemblyDevelopmentExposureAudit`
3. `StrategyAssemblyDevelopmentRecoveryDecision`

Artifact hashes exclude timestamps, operators, absolute paths, and random
database UUIDs. The database UUIDs are still retained as separately validated
Strategy provenance. Storage is append-only and rejects identity conflicts.
