# M6-02 Feed/Scope Readiness and Evidence

Preflight V3 composes the frozen V2 checks with process-owned feed readiness and
durable scope verification. It reports technical readiness separately from real
provider configuration/validation. No real adapter validation authority exists in
this milestone; test connectivity cannot imply real operational validation.
Dry Run V3 always has `actual_activation_allowed = false` and no activation side
effects. M6-01 artifacts remain immutable.

The intended completed foundation state is
`M6_PAPER_FEED_SCOPE_FOUNDATION_READY_CONFIGURATION_PENDING`, with handoff
`AWAITING_OPERATIONAL_FEED_AND_INSTRUMENT_SCOPE_INPUTS`.

These five blockers remain:

- PAPER_MARKET_DATA_SOURCE_NOT_OPERATIONAL
- INSTRUMENT_ALLOWLIST_NOT_CONFIGURED
- HUMAN_GOVERNANCE_APPROVAL_ABSENT
- PAPER_ACTIVATION_AUTHORITY_ABSENT
- PAPER_ENVIRONMENT_DISABLED

Feed and scope engineering improvements do not mark either configuration blocker
resolved. Real provider and explicit durable non-test scope inputs are separate
future decisions. This milestone does not solicit approval, create ACTIVE
activation, set PAPER_ENABLED or enable LIVE.

## Evidence construction

The fixed registry contains 69 executable parametrized scenarios. Evaluation is
constructed from actual pytest JUnit results; missing, duplicate, failed, skipped
or errored scenarios are rejected. Persistence/restart/audit-failure and migration
test evidence is required too. Additional hardening tests cover multi-instrument
reconnect, error sanitization, revision invalidation and artifact tampering.
Parser unit tests use explicitly synthetic XML and never constitute final
milestone evidence.

The architecture, scope decision, evaluation and remediation registry bind all
four M6-01 hashes. A typed aggregate verifies cross-artifact hashes. Canonical
hashes exclude run duration, temporary database names and filesystem paths.
Artifacts include no market prices, provider payloads or credentials.

Tests use TEST_ONLY providers, fixed synthetic facts and temporary paths/databases.
Unit feed scenarios forbid socket connection calls. The service imports no broker,
research or market-data download adapter and does not read Parquet. Real Provider,
broker, research and protected 2027 access remain zero. Future 2027 stays
NOT_FETCHED / NOT_OBSERVED.

Final verification includes Ruff, full mypy, targeted M6-02, M6-01/M5 regressions,
integration/migrations, development Alembic current/check, diff checks and one full
pytest run. See the milestone completion report for measured results and hashes.

## Verified completion

- Ruff: PASS; full mypy: 691 source files PASS.
- M6-02 targeted: 77 passed (69 registered scenarios plus additional tests).
- M6-01 regression: 23 passed; M5 unit regression: 183 passed.
- Integration regression: 292 passed, including M5 persistence and migrations.
- Full pytest, run once: 2523 passed; 3 opt-in external tests deselected by the
  unchanged project configuration. No tests were removed or newly skipped.
- Isolated 0019 → 0020 → 0019 → 0020: PASS.
- Development: 0020 head; Alembic check reports no pending operations.
- Artifact reload, cross-bindings and determinism: PASS. Targeted and full-suite
  evidence produce identical artifacts.
- Development governance/order/trade facts remained unchanged; research Runs
  and Metrics remained 188/188. The three new configuration/feed tables are empty.

The initial direct pytest console-script invocation of the integration subset
failed collection because the project root was absent from its import path.
The project interpreter imported QuantOS successfully; `python -m pytest`
collected and executed every integration test without changing tests or checks.
Use `.venv/bin/python -m pytest` from the repository root.

Frozen artifacts: [M6-02 artifact set](m6-paper-feed-scope-artifacts.json).
Final foundation state and handoff are the configuration-pending values above;
all five activation blockers remain. No real Provider, formal allowlist, human
approval or ACTIVE activation has been created. The next step requires explicit
external/human inputs and is not authorized by this completion.
