# Independent Research Dataset Foundation

## Purpose and boundary

M1-17 acquires and qualifies an independent historical dataset foundation for
future post-holdout hypothesis research. It does not execute a Strategy,
Benchmark, Backtest, Metrics calculation, governance transition, or research
observation. Qualification is permission for a later governed milestone to
propose execution; it is not evidence that any hypothesis works.

The Provider is fixed to Tiingo. The complete predeclared universe is
`SPY/ARCX`, `QQQ/XNAS`, and `IWM/ARCX`, in that order. Bars are raw/NONE daily
facts. Prices and quantities cross the Adapter boundary as `Decimal`; no
provider-adjusted field is stored as raw data.

## Frozen ranges and technical context

- Acquisition: `[2009-12-01, 2022-01-01)` (provider end date 2021-12-31).
- Development evaluation: `[2010-01-01, 2018-01-01)`.
- Development Snapshot: `[2009-12-01, 2018-01-01)`.
- Validation evaluation: `[2018-01-01, 2022-01-01)`.
- Validation Snapshot: `[2017-12-01, 2022-01-01)`.

The December 2009 and December 2017 extensions are technical warmup context
only. They populate point-in-time history, have `included_in_metrics = false`,
and cannot create callbacks or economic effects.

## Coverage and calendar authority

Qualification compares each Instrument and calendar year with the reviewed
ARCX/XNAS session authority. It does not infer sessions from weekdays or from
provider rows. Every one of the 39 Instrument-year groups must have
`expected == received`, with zero missing, duplicate, and invalid rows and a
coverage ratio of one. The calendar preserves special closures, published early
closes, DST-aware New York time, and exact UTC close timestamps.

Each Instrument also has an explicit authoritative Corporate Action component,
including an explicit empty component when no action exists. Supported types
are cash dividend, split, and reverse split. Any unsupported or unresolved
action blocks qualification.

## Historical Revision Governance

Tiingo revised the `SPY/ARCX` cash dividend with ex-date `2021-12-17`. The
immutable legacy DataHub fact remains canonical v1 (`1.633485 USD`) with hash
`fceeb774ffcc596dd8b7d1309db20970c398dbfda1afdd3fa4fbd678371c6ac2`.
The State Street-supported M1-17R2 review accepted canonical v2
(`1.636431 USD`) with hash
`0b44401739408c82d7dded112a88c4ff553b7326ce444ff6db7c85ce3ed20ec1`.
The reviewed Registry hash is
`912f760bffa1836993ec4f69947dff83263fe5d15f861b9de4316d20014cca20`.

M1-17 does not overwrite the legacy Corporate Action Parquet. Existing
Snapshots continue to reproduce v1. The new Validation Snapshot has an
immutable companion binding that pins the logical action identity, canonical
version 2, canonical hash, and Registry hash. The Development scope does not
contain that action, so its companion binding is intentionally empty rather
than fabricating a relationship. No component resolves a mutable global
“latest” action.

If QQQ or IWM presents a different economic value for an existing logical
action, the import fails closed and requires a separate conflict and review.
The SPY review is not blanket permission to accept other revisions.

## Immutable artifacts

Two independently created Dataset Snapshots per role must have distinct UUIDs
and identical content hashes. Each Snapshot is validated and reloaded from
disk, queried through `SnapshotDataProvider` without network access, and paired
with a content-addressed revision binding. The deterministic Qualification
binds the M1-16 Ledger, provider, universe, evaluation/context boundaries,
Instrument identities, calendar hashes, all 39 coverage records, Corporate
Action components, revision Registry and bindings, Snapshot hashes, warmup
evidence, contamination facts, offline status, and zero-side-effect facts.

`ResearchDatasetFoundationBinding` then pins the Ledger hash, both Snapshot
hashes, Qualification hash, reviewed Registry hash, and both revision-binding
hashes. A later M1-18 protocol must cite this exact immutable foundation rather
than reading mutable DataHub “latest” state.

## Research contamination and 2027 protection

The 2010–2021 history is fetched and qualified for research, but it is not
claimed to be strict unseen data. Prior context and observations remain recorded
truthfully. Full calendar 2027 remains `NOT_FETCHED / NOT_OBSERVED` and reserved
as the future strict-holdout candidate. M1-17 checks local metadata before and
after acquisition and never requests 2022+ or 2027 data.

## Security and limitations

Provider and database credentials are runtime present/missing gates. Their
values, lengths, prefixes, and suffixes are never logged or persisted. Real
Parquet and research artifacts remain ignored by Git. Offline verification runs
after the Provider token has been removed from the acquisition subprocess.

This milestone creates data infrastructure only. It provides no trading
capability, strategy approval, investment recommendation, expected-return
claim, or assurance of future performance.
