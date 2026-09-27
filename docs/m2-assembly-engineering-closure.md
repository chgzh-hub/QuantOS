# M2 Assembly Engineering Closure

M2-08 closes Assembly engineering without reopening Assembly Research Cycle 1.
The immutable closure state is:

- Research: `M2_ASSEMBLY_RESEARCH_CYCLE_1_CLOSED`
- Engineering: `M2_ASSEMBLY_ENGINEERING_COMPLETE`
- Overall: `M2_ENGINEERING_COMPLETE_RESEARCH_DEFERRED`
- Empirically selected Assembly candidate: `NONE`

The runtime `simple_trend_filter_assembled_target_percent@1.0.0` is frozen as an
`ENGINEERING_REFERENCE_RUNTIME`. It may support API integration, synthetic
Portfolio/Risk input tests, execution-pipeline integration, and synthetic
end-to-end tests. It is not an empirically selected, validated, or approved
strategy.

## Authority and C4

The closure binds the full M1→M2 and M2-01 through M2-07 authority chain. In
particular, it binds M2-07 engineering provenance
`5f2747b30733fe9a8083aba58cb85282cdad07488c3a09f5c11bf4f742d90967`,
repair `6514119db8ce5c8f09520d16418c30563d1f8fd47612abeb9cfb71bda1e12048`,
and hardening `52066d4dc5e9026e88c6ecbbc9574cbca8d55c89182d1dee409870e6d32d627f`.

C4 remains `ENGINEERING_REFERENCE_ONLY` because it provides the
`MAXIMAL_INTEGRATION_SURFACE_REFERENCE`. No research selection, performance
ranking, approval, PAPER authorization, or LIVE authorization follows from that
role.

## Frozen strategy boundary

The only permitted application path is:

```text
Strategy
→ Signal / State
→ OrderIntent
→ RiskEngine
→ ExecutionEngine
→ BrokerAdapter
```

Strategy terminates at `OrderIntent`. It cannot call a broker, place an order,
bypass RiskEngine, mutate Portfolio, or create `Order` or `Trade` facts.

## Dataset and execution protection

M2-08 reads authority metadata only. It does not read 2010–2017 Development
performance or 2018–2021 Validation performance. The 2027 state remains
`NOT_FETCHED / NOT_OBSERVED`, with zero access.

The closure records zero Strategy runs, Backtests, Metrics, Replays, Provider
calls, Snapshot changes, Approvals, PAPER/LIVE actions, and production `Signal`,
`OrderIntent`, `RiskDecision`, `Order`, or `Trade` creation. Synthetic unit-test
objects are engineering fixtures and are not production facts.

## Artifact

The append-only `StrategyAssemblyEngineeringClosure` is stored below the ignored
local research artifact root. It is deterministic, identity-hashed, reloadable,
tamper-detecting, and conflict-rejecting. Its closure hash is
`a4034c8f70ecfa28776a1b9b3cfb45930bad1d9637f41cc9d39990b1a6b7d12a`.

M2 Research can be reopened only through a separate, preregistered research
cycle. M3 Portfolio/Risk engineering does not depend on such reopening.
