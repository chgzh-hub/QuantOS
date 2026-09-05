# Strategy Runtime

M0-21 establishes the governed boundary between a strategy description and trusted
Python runtime code. It does not add an investment strategy, parameter optimization,
paper trading, live trading, a broker, or a plugin system.

## Governance vs Runtime

`Strategy` is the stable business identity and owns `strategy_code`.

`StrategyVersion` is the research and governance version. It records lifecycle
status, `spec_hash`, `code_hash`, and `git_commit`. Human governance remains the
only path to APPROVED.

`StrategySpecification` is the immutable, non-executable behavior declaration. A
new specification may contain one controlled `StrategyRuntimeSpec` with an exact
runtime ID, strict semantic version, and parameter-schema version.

A Runtime is trusted application code registered by developers. Runtime version is
the version of that Python implementation contract; it can differ from the
StrategyVersion. Changing either binding represents a behavior change and requires
a new governed specification/version rather than mutating an approved version.

## Registry

`StrategyRuntimeRegistry` is constructed and injected explicitly. Application
composition registers immutable definitions and then freezes the registry before
creating a `StrategyRuntimeFactory`.

The registry supports exact register, get, contains, list, and freeze operations.
It has no global singleton, latest-version resolution, filesystem discovery,
network discovery, hot replacement, or cached Strategy instance.

Lookup always uses the exact runtime ID and version. Unknown IDs, unavailable
versions, duplicate registrations, and registration after freeze fail closed.

## No Dynamic Code

QuantOS does not evaluate source text from PostgreSQL, YAML, uploads, or parameters.
The runtime path uses no `eval`, `exec`, user-controlled import string,
`importlib.import_module`, filesystem plugin scan, or setuptools entry point.

Only code imported and explicitly registered by the trusted application composition
can become a runtime definition.

## Parameters

The binding path is:

```text
StrategySpecification ParameterSpec
→ StrategyParameterBinder
→ strict frozen StrategyParameters model
→ trusted Strategy factory
```

Supported declaration types are INTEGER, DECIMAL, BOOLEAN, and STRING. Every
runtime model field must have exactly one specification parameter. Missing,
additional, duplicate, wrongly typed, float-based Decimal, constraint-violating,
or implicitly defaulted behavior parameters fail closed.

Decimal strings are converted directly to `Decimal`; they never pass through
`float`. Runtime parameter models are frozen and reject extra fields. Strategy
parameters are behavior configuration only. Names associated with credentials,
including password, token, secret, API key, private key, and authorization, are
rejected. Credentials belong in a separate approved secret-management boundary.

Strategy parameters and `BacktestConfig` remain distinct. Parameters affect trusted
strategy behavior; BacktestConfig controls the simulation range, cash, adjustment,
execution mode, and deterministic seed.

## Runtime Version

StrategyVersion answers which governed research definition is being evaluated.
Runtime version answers which registered Python implementation contract is used.
Runtime version does not replace `code_hash` or `git_commit`; all three are retained
as complementary provenance.

The first release documents that the executing environment must correspond to the
declared repository provenance. It does not automatically change Git checkout or
scan source files to derive another code hash.

## Parameter Hash

`runtime_parameter_hash` is SHA-256 over canonical JSON containing:

- exact runtime ID and version;
- parameter-schema version;
- parameters sorted by name;
- declared scalar type;
- normalized value.

Decimal values use stable strings, booleans remain JSON booleans, integers remain
JSON integers, and floats are forbidden. Declaration order cannot change the hash;
a behavior value change does.

## Fresh Instance

The registry stores factories and definitions, never Strategy instances. Every
factory call creates a new Strategy object with a new isolated mutable runtime
state. The typed parameters and provenance are immutable.

## Capabilities

A definition declares whether its runtime uses:

- point-in-time history;
- indicators;
- signal emission;
- OrderIntent emission.

BacktestContext enforces the declaration. Undeclared access fails with
`StrategyCapabilityError`. Capabilities are a trusted runtime contract and
observability boundary, not a general Python permissions system.

`StrategyRuntimeCapabilities` is deliberately separate from data-provider
capabilities: one describes runtime needs, while the other describes available
data operations.

## History Requirements

`minimum_history_bars` is a hard preflight requirement for each instrument in the
frozen Dataset Snapshot. The check occurs after snapshot warmup has been loaded and
before `on_start`.

Insufficient history raises `StrategyHistoryRequirementError`. QuantOS does not
expand the Snapshot, query a current mutable DataHub, fill calendar gaps, or invent
warmup Bars. A zero minimum remains valid for runtimes designed to observe
Indicator `ready=false` during warmup.

## Governed Backtest Boundary

`BacktestService.run_strategy_version` accepts only governed IDs and BacktestConfig.
It loads Strategy, StrategyVersion, StrategySpecification, and DatasetSnapshot,
uses StrategyRuntimeFactory, then calls the low-level engine. There is no formal
service parameter for a caller-provided Strategy object.

`BacktestEngine` remains a low-level execution primitive so isolated engine unit
tests can inject synthetic test strategies. It is not the governed application
entry point.

Synthetic runtimes live only under `tests/`; production code contains infrastructure
but no real research or investment strategy.

## Reproducible Input

The complete research input identity is:

```text
StrategyVersion
+ StrategySpecification
+ Strategy Runtime Version
+ Runtime Parameter Hash
+ DatasetSnapshot
+ BacktestConfig
= Backtest Input Identity
```

`BACKTEST_INPUT_HASH_VERSION` is 2. Runtime ID, runtime version, and parameter hash
are included in `input_hash`. New persisted runs store those fields plus the hash
version. Legacy version-1 rows may retain null runtime provenance without rewriting
historical hashes.

Runtime provenance belongs to input identity. It is not added separately to
metrics hash or behavioral result hash; two different inputs that produce identical
observable behavior may have the same result identity.

The full parameter payload is not duplicated in `backtest_runs`. The immutable
StrategySpecification remains its authoritative source, while the run stores its
specification hash and runtime parameter hash for verification and audit.

## Security

The Runtime Registry is not a sandbox for arbitrary or uploaded Python. Registered
code is trusted application code and still follows QuantOS boundaries: no direct
database, mutable DataProvider, Broker, credential, or network access through the
BacktestContext.

QuantOS does not claim that capability declarations make unknown Python safe.

## Current Limitations

- no real strategies;
- no plugin marketplace or automatic module loading;
- no runtime hot reload;
- no arbitrary uploaded code;
- no parameter optimization;
- no Snapshot expansion for missing history;
- no paper or live trading;
- no broker integration.
