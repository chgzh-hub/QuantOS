# Historical Data Revision Governance

## Problem

Historical provider data can change after QuantOS has already frozen it. A
changed response is evidence of a revision, not permission to overwrite an
immutable DataHub fact. Provider observations, review decisions, canonical
facts, and Snapshot bindings therefore have separate identities and hashes.

`HISTORICAL_REVISION_GOVERNANCE_VERSION = 1` defines the first deterministic
artifact contract.

## Provider Observation

A `ProviderObservation` records what one provider dataset reported at one
retrieval time. It contains the stable Instrument and logical action identity,
typed economic fields, retrieval time, adapter version, a sanitized source
payload hash, and a deterministic observation hash. It is evidence and is not
automatically canonical truth.

Request URLs with credentials, authorization headers, and raw responses are not
stored. Provenance strings containing credential-like query/header markers are
rejected.

## Immutable Historical Fact

Existing Corporate Action Parquet, Reference manifests, and Dataset Snapshots
remain immutable. An existing fact is not automatically correct merely because
it was stored first, but review never changes its bytes or hash.

## Revision Conflict

The logical action identity excludes amount, ratio, and other revisable economic
fields. It includes Instrument UUID, symbol/exchange, action type, an anchor
ex-date, a provider-independent distribution kind, and an explicit sequence.
The sequence prevents same-date multiple distributions from being collapsed
into a date-only key; ambiguous events fail closed until those distinguishing
facts are reviewed.

Equal logical identity plus equal economic fields is an idempotent observation.
Equal logical identity plus different economic fields creates an explicit
`HistoricalDataRevisionConflict`. Types are `VALUE_REVISION`, `DATE_REVISION`,
`STATUS_REVISION`, `CANCELLATION`, `DUPLICATE_SOURCE`,
`UNSUPPORTED_REVISION`, and `UNKNOWN`.

## Canonical Version

Review permits only `CONFIRM_EXISTING`, `ACCEPT_REVISION`, or `UNRESOLVED`.
There is no newest-wins or existing-wins rule.

- `CONFIRM_EXISTING` keeps canonical v1 and preserves the rejected provider
  observation and decision provenance.
- `ACCEPT_REVISION` creates canonical v2, links v1 through `supersedes`, and
  retains v1 unchanged.
- `UNRESOLVED` keeps economic research qualification blocked.

`supersedes` is a provenance edge, not deletion or mutation.

## Independent Verification

For fund distributions, issuer or sponsor evidence is preferred over secondary
market-data sites. The audit stores normalized evidence fields plus document and
evidence hashes, rather than treating a mutable web page as canonical content.

For SPY, the authoritative source used in M1-17R is State Street's official
[SPDR ETF Historical Distributions](https://www.ssga.com/library-content/products/fund-data/etfs/us/spdr-etf-historical-distributions.xlsx),
linked from its official
[ETF Dividend Distributions](https://www.ssga.com/us/en/intermediary/resources/documents/etf-dividend-distributions)
resource. The downloaded document SHA-256 for this review retrieval was
`18ae096941de56b8cb7e9f9d8041d23665c5aa99813163e578546e406c5fa137`.

Tiingo documents a detailed per-ticker distribution endpoint in addition to EOD
`divCash`. That endpoint is a provider cross-check, not independent issuer
authority. Entitlement failures must be reported; they must not be bypassed.

## SPY Case Study

The frozen DataHub action is `SPY/ARCX`, `CASH_DIVIDEND`, ex-date
`2021-12-17`, action ID `cfa858ee-8472-50ac-b7a5-b37975df4c84`, source
`tiingo:eod:v1`, with `cash_amount = 1.633485 USD`.

State Street's official workbook contains one matching SPY row with ex-date
`2021-12-17`, record date `2021-12-20`, payable date `2022-01-31`, and total
dividend `1.636431 USD` (with zero short- and long-term capital-gain
distributions).

M1-17R2 re-fetched only the single `2021-12-17` Tiingo EOD observation. Its
`divCash` was exactly `1.636431`, matching the State Street issuer evidence with
no rounding tolerance. The detailed Tiingo distribution endpoint was not
available under the current entitlement and was not bypassed.

The explicit review decision is `ACCEPT_REVISION`. Canonical v1 remains
`1.633485 USD`; canonical v2 is `1.636431 USD` and explicitly supersedes v1.
The reviewed Registry hash is
`912f760bffa1836993ec4f69947dff83263fe5d15f861b9de4316d20014cca20`.
Legacy Parquet and existing Snapshots remain unchanged.

No price, performance, Strategy, Benchmark, Backtest, or Metrics calculation is
part of this review.

## Snapshot Compatibility

Old Snapshot schema v1 remains readable and unchanged. A new Snapshot may gain
a companion `CanonicalCorporateActionSnapshotBinding` artifact that pins the
exact registry hash and `(logical_action_id, canonical_version, canonical_hash)`
for every governed action. No consumer may resolve a mutable global “latest”
version.

## Fail-Closed Rules

- A changed provider response never overwrites an immutable fact.
- A new value never wins merely because it is newer.
- An old value never wins merely because it was stored first.
- Only first-party-supported explicit review can unblock a conflict.
- Unresolved and ambiguous revisions block economic research qualification.
- Legacy action storage remains unchanged; accepted revisions live in the
  versioned registry and must be explicitly bound by new Snapshots.
- Provider credentials and database passwords are present/missing gates only.
- 2027 data is outside this workflow and must remain not fetched/not observed.

## Why We Never Overwrite

Overwriting would make historical research silently depend on a provider's
current answer rather than the exact facts used at execution time. Versioned
canonical facts preserve both correction capability and reproducibility: old
research keeps v1; new research may explicitly bind reviewed v2; all evidence
and decisions remain auditable.
