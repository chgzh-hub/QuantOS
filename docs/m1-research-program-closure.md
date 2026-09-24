# M1 Research Program Closure

M1-47 closes the research portion of M1 after loading the exact H1–H5 frozen
authorities. It creates no new hypothesis, candidate, StrategyVersion,
research observation, approval, or execution.

## Final hypothesis states

- H1: `MECHANISM_REPLICATED_STRICT_HOLDOUT_DEFERRED`
- H2: `MECHANISM_REPLICATED_FUTURE_HOLDOUT_DEFERRED`
- H3: `DEVELOPMENT_TRADEOFF_NOT_SUPPORTED_NO_VALIDATION_CANDIDATE`
- H4: `MECHANISM_REPLICATED_FUTURE_HOLDOUT_DEFERRED`
- H5: `DEVELOPMENT_SUPPORTED_VALIDATION_EXPOSED_AND_INVALIDATED_FUTURE_HOLDOUT_PROTECTED`

H3 is not promoted to replicated. H5 keeps its valid Development support while
its failed result-bearing Validation attempt remains invalidated; it is neither
confirmed nor ordinarily falsified.

## Program state

The final research state is `M1_RESEARCH_PROGRAM_COMPLETE`, with
`ACTIVE_M1_HYPOTHESES = 0`. There is no pending H5 retry. Research completion
does not mean that QuantOS is complete and does not authorize Strategy
Approval, PAPER, LIVE, or production use.

The next handoff state is
`READY_FOR_M1_FINAL_ENGINEERING_CLOSURE_AND_M2_HANDOFF`. The known
`PRE_EXISTING_TYPE_DEBT`—24 issues in five historical scripts—remains an
explicit M1-48 engineering input.

## Assembly boundary

H1, H2, and H4 are eligible only for future assembly consideration. H3 is
ineligible and H5 remains research-only. M1-47 does not combine or execute any
of them. A future combination requires a new preregistered Strategy Assembly
Protocol and independent evaluation of interactions.

## Future holdout

2027 remains `NOT_FETCHED / NOT_OBSERVED`. The closure policy is
`PRESERVE_2027_FOR_FUTURE_PREREGISTERED_STRATEGY_LEVEL_EVALUATION`. Future
unseen data cannot be consumed repeatedly, used as an engineering retry, or
observed after every assembly adjustment.
