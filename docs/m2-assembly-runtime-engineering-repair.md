# M2-07 Assembly Runtime Engineering Repair

## Boundary

M2-07 is `ENGINEERING_ONLY`. M2 Research Cycle 1 remains closed, and this
repair creates no Development, Validation, selection, ranking, Approval, or
trading evidence. No historical market file, Provider, Snapshot, or 2027 data
was accessed.

## Static failure path

The audited M2-05 path is:

```text
load input -> state path -> execution -> result -> metrics -> diagnostics
-> comparison -> redundancy -> evaluation -> persistence
```

The surviving M2-05 handler retained only `TypeError`; it did not retain a
message or traceback. M2-07 therefore does not claim cryptographic recovery of
the historical exception.

## Synthetic reproduction

A synthetic target sequence containing `Decimal` values reproduced:

```text
TypeError: Object of type Decimal is not JSON serializable
```

The terminal boundary was `sequence_hash` -> `canonical_json_bytes` ->
`json.dumps`, where the offending input was `tuple[Decimal, ...]`. The source
operation was `quantos/data/snapshot/hashing.py:17` in
`canonical_json_bytes`. This is classified as
`ROOT_CAUSE_CONSISTENT_WITH_M2_05_FAILURE`, not proven historical identity.

Root-cause classification: `SERIALIZATION_DEFECT`.

## Semantic impact audit

The defect is `NON_SEMANTIC_ENGINEERING_DEFECT`. The patch changes only the
diagnostic target-sequence hash boundary by converting each Decimal to its
exact string representation before canonical JSON encoding. It does not alter:

- Raw SMA regime semantics
- H4 hysteresis
- H1 confirmation
- H2 minimum hold
- latch creation, execution, or cancellation
- final ON/OFF state or TARGET_PERCENT mapping
- C0-C4 registry or configuration identities
- redundancy formulas or selection rules

The regression was recorded as `FAIL_BEFORE_FIX / PASS_AFTER_FIX`.

## Provenance and versioning

The M2-05 code provenance
`d27d01fb27cbc63b516545f86e1a2ee3459d7ef2982b451041a85f29daaf1ef9`
remains immutable. M2-07 creates a separate engineering code provenance and
repair hash.

The runtime implementation and emitted strategy results are unchanged, so
`simple_trend_filter_assembled_target_percent@1.0.0` remains the historical
failed-attempt identity. No StrategyVersion was created or modified. The
serialization repair is governed through immutable engineering patch
provenance; it must not be represented as research evidence.

## Atomicity

QuantOS retains the existing per-run transaction boundary. A successful run,
metrics row, and two metadata rows are committed in one database transaction.
If database persistence fails, newly staged artifacts are cleaned up. Matrix
progress may contain complete earlier runs, but no run may appear successfully
persisted with only a partial row set. The monotonic exposure ledger makes that
distinction explicit.

## Immutable artifact

`StrategyAssemblyRuntimeEngineeringRepair` binds the authority chain, static
path, synthetic reproduction, semantic audit, patch and test identities,
repaired provenance, diagnostics design, C0-C4 checks, and zero-access gates.
It is append-only, reload-validated, and tamper-detectable.
