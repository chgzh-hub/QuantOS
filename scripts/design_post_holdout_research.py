"""Create the offline M1-16 hypothesis ledger without executing research."""

from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path

from quantos.research.holdout_attribution_artifacts import (
    HoldoutAttributionArtifactStore,
)
from quantos.research.holdout_execution_artifacts import (
    StrictHoldoutExecutionArtifactStore,
)
from quantos.research.post_holdout_hypotheses_artifacts import (
    ResearchHypothesisArtifactStore,
)
from quantos.research.post_holdout_hypotheses_models import (
    DatasetRole,
    FutureResearchExperimentTemplate,
    HypothesisStatus,
    ResearchContaminationMap,
    ResearchDatasetRequirement,
    ResearchDataState,
    ResearchEvidenceSource,
    ResearchHypothesis,
    ResearchHypothesisLedger,
    ResearchMechanism,
    ResearchObservationState,
    ResearchYearStatus,
    require_no_local_price_metadata,
)

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data/parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
MANIFEST_PATH = DATA_ROOT / "manifest.json"
OUTPUT_ROOT = RESEARCH_ROOT / "m1-16"
EXPECTED_FORMAL_RESULT_HASH = (
    "c12d400db41a373314b0a1fb41d223fe505eb44d7b07cd800fe8720d6a5f4ffb"
)
EXPECTED_ATTRIBUTION_HASH = (
    "1cda1b0c0e2ea7402119f670a04efa12822e3de186fbed590b97931dc5c6b898"
)
FIXED_VARIABLES = (
    "baseline SimpleTrendFilterTargetPercent behavior remains fixed except the "
    "single declared mechanism",
    "sma_period=5",
    "target_percent=1",
    "long-only cash-only single-strategy semantics",
    "initial_cash=10000 USD",
    "commission=0.001",
    "slippage=5 bps",
    "NEXT_BAR_CLOSE",
    "raw/NONE prices with explicit corporate-action accounting",
    "benchmark, metrics, calendar rules, and accounting remain fixed",
)
ANTI_LEAKAGE_RULES = (
    "do not use 2025 to validate a post-holdout hypothesis",
    "do not use 2027 for development or validation",
    "vary one principal behavioral mechanism at a time",
    "do not select calendar ranges or instruments after observing performance",
    "do not tune or rank alternatives on future validation or holdout results",
    "create a separate governed StrategyVersion only after future authorization",
)


def _manifest_metadata() -> dict[str, object]:
    """Read the JSON manifest only; this function never opens a Parquet file."""
    document = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise RuntimeError("Local market-data manifest is malformed.")
    return document


def _confirm_2026_provenance(manifest: dict[str, object]) -> None:
    files = manifest.get("files")
    if not isinstance(files, list):
        raise RuntimeError("Local market-data manifest is malformed.")
    matches = [
        item
        for item in files
        if isinstance(item, dict)
        and item.get("partition_year") == 2026
        and item.get("partition_month") == 8
        and item.get("exchange") == "ARCX"
        and item.get("timeframe") == "1d"
        and item.get("source") == "alpha_vantage"
    ]
    if not matches:
        raise RuntimeError("Known 2026-08 Alpha Vantage metadata is absent.")


def _datasets() -> tuple[
    ResearchDatasetRequirement,
    ResearchDatasetRequirement,
    ResearchDatasetRequirement,
]:
    development = ResearchDatasetRequirement(
        role=DatasetRole.DEVELOPMENT,
        start=date(2010, 1, 1),
        end=date(2017, 12, 31),
        instruments=("SPY", "QQQ", "IWM"),
    )
    validation = ResearchDatasetRequirement(
        role=DatasetRole.VALIDATION,
        start=date(2018, 1, 1),
        end=date(2021, 12, 31),
        instruments=("SPY", "QQQ", "IWM"),
    )
    future_holdout = ResearchDatasetRequirement(
        role=DatasetRole.FUTURE_STRICT_HOLDOUT_CANDIDATE,
        start=date(2027, 1, 1),
        end=date(2027, 12, 31),
        instruments=("SPY", "QQQ", "IWM"),
    )
    return development, validation, future_holdout


def _contamination_map() -> ResearchContaminationMap:
    return ResearchContaminationMap(
        years=(
            ResearchYearStatus(
                year=2022,
                data_state=ResearchDataState.OBSERVED,
                observation_state=ResearchObservationState.DEVELOPMENT,
                provenance=("M1-10 development evidence",),
            ),
            ResearchYearStatus(
                year=2023,
                data_state=ResearchDataState.OBSERVED,
                observation_state=ResearchObservationState.VALIDATION,
                provenance=("M1-10 validation evidence",),
            ),
            ResearchYearStatus(
                year=2024,
                data_state=ResearchDataState.OBSERVED,
                observation_state=ResearchObservationState.OOS,
                provenance=("M1-10 observed OOS evidence",),
            ),
            ResearchYearStatus(
                year=2025,
                data_state=ResearchDataState.EVALUATED,
                observation_state=(ResearchObservationState.STRICT_HOLDOUT_CONSUMED),
                provenance=("M1-14 formal strict holdout", "M1-15 attribution"),
            ),
            ResearchYearStatus(
                year=2026,
                data_state=ResearchDataState.CONTAMINATED,
                observation_state=ResearchObservationState.PARTIALLY_EVALUATED,
                provenance=(
                    "Alpha Vantage",
                    "SPY / ARCX",
                    "2026-08",
                    "M1-07",
                    "real smoke / Benchmark / Strategy observation",
                ),
            ),
            ResearchYearStatus(
                year=2027,
                data_state=ResearchDataState.NOT_FETCHED,
                observation_state=ResearchObservationState.NOT_OBSERVED,
                designation=DatasetRole.FUTURE_STRICT_HOLDOUT_CANDIDATE,
                provenance=("local metadata gate passed during M1-16",),
            ),
        )
    )


def _hypotheses(
    *, formal_result_hash: str, attribution_hash: str
) -> tuple[ResearchHypothesis, ...]:
    common_dataset = (
        "predeclared 2010-2017 development and 2018-2021 validation ranges",
        "SPY, QQQ, and IWM declared together before performance observation",
        "multiple market regimes without selecting dates by observed regime",
        "2025 and 2027 excluded from development and validation",
    )
    common_forbidden = (
        "change the mechanism definition after seeing validation results",
        "change calendar ranges, instruments, costs, or benchmark post hoc",
        "reuse 2025 as validation or claim 2026 as a full unseen year",
        "optimize a composite performance score",
    )
    common_metrics = (
        "total_return",
        "cagr",
        "max_drawdown",
        "annualized_volatility",
        "sharpe_ratio",
        "turnover",
        "execution_cost",
        "time_invested",
        "average_capital_deployed",
        "whipsaw_count",
        "average_holding_duration",
        "regime_transitions",
        "short_cycle_ratio",
    )

    def evidence(*facts: str) -> ResearchEvidenceSource:
        return ResearchEvidenceSource(
            formal_result_hash=formal_result_hash,
            attribution_hash=attribution_hash,
            observed_facts=facts,
        )

    return (
        ResearchHypothesis.create(
            statement=(
                "Requiring persistence before a signal changes exposure may reduce "
                "the short-cycle behavior observed in 2025."
            ),
            mechanism=ResearchMechanism.SIGNAL_PERSISTENCE,
            evidence_source=evidence(
                "20 of 31 closed cycles met the fixed short-cycle definition",
                "62 regime transitions were observed",
            ),
            potential_benefit=(
                "Fewer short cycles, lower turnover, and lower execution cost."
            ),
            potential_downside=(
                "Confirmation can delay entries and exits and miss rapid reversals."
            ),
            falsifiable_prediction=(
                "On predeclared independent data, a persistence-only variant has a "
                "lower short-cycle ratio and fewer regime transitions than the fixed "
                "baseline; failure on either mechanism metric falsifies the claim."
            ),
            allowed_future_changes=(
                "one predeclared signal-persistence rule",
                "a new governed StrategyVersion after separate authorization",
            ),
            forbidden_posthoc_changes=common_forbidden,
            required_dataset_properties=common_dataset,
            required_metrics=common_metrics,
            status=HypothesisStatus.PROPOSED,
        ),
        ResearchHypothesis.create(
            statement=(
                "A predeclared holding constraint may reduce rapid exit/re-entry "
                "cycles without changing the underlying signal definition."
            ),
            mechanism=ResearchMechanism.HOLDING_CONSTRAINT,
            evidence_source=evidence(
                "median closed-cycle holding duration was 5 bars",
                "average closed-cycle holding duration was about 4.94 bars",
                "20 of 31 closed cycles were short cycles",
            ),
            potential_benefit="Less rapid churning and fewer execution-cost events.",
            potential_downside=(
                "A holding constraint can delay protective exits and increase "
                "drawdown or losses during abrupt declines."
            ),
            falsifiable_prediction=(
                "On predeclared independent data, a holding-constraint-only variant "
                "increases average holding duration and reduces short-cycle count; "
                "failure on either mechanism outcome falsifies the claim."
            ),
            allowed_future_changes=(
                "one predeclared holding-duration or exit-confirmation constraint",
                "a new governed StrategyVersion after separate authorization",
            ),
            forbidden_posthoc_changes=common_forbidden,
            required_dataset_properties=common_dataset,
            required_metrics=common_metrics,
            status=HypothesisStatus.PROPOSED,
        ),
        ResearchHypothesis.create(
            statement=(
                "A predeclared exposure-control mechanism may preserve some risk "
                "reduction while making the opportunity cost of cash explicit."
            ),
            mechanism=ResearchMechanism.EXPOSURE_CONTROL,
            evidence_source=evidence(
                "strategy was invested for 61.2% of evaluation bars",
                "average capital deployed was about 59.23%",
                "2025 risk and return differences coexisted with material cash time",
            ),
            potential_benefit=(
                "Explicitly quantify whether lower exposure reduces volatility or "
                "drawdown consistently."
            ),
            potential_downside=(
                "More cash can forgo positive market participation and reduce return."
            ),
            falsifiable_prediction=(
                "On predeclared independent data, an exposure-control-only variant "
                "changes time invested and average capital deployed in its declared "
                "direction; absent that exposure change, the mechanism is falsified."
            ),
            allowed_future_changes=(
                "one predeclared exposure-control rule",
                "a new governed StrategyVersion after separate authorization",
            ),
            forbidden_posthoc_changes=common_forbidden,
            required_dataset_properties=common_dataset,
            required_metrics=common_metrics,
            status=HypothesisStatus.PROPOSED,
        ),
        ResearchHypothesis.create(
            statement=(
                "A structural turnover-control mechanism may reduce the economic "
                "drag of repeated transitions under unchanged cost assumptions."
            ),
            mechanism=ResearchMechanism.TURNOVER_CONTROL,
            evidence_source=evidence(
                "strategy turnover was about 59.80",
                "strategy execution cost was about 896.77 USD",
                "31 buys and 31 sells were observed",
            ),
            potential_benefit=(
                "Lower turnover and cost through behavior rather than optimistic cost "
                "assumptions."
            ),
            potential_downside=(
                "Reduced responsiveness may retain unwanted exposure or miss new "
                "opportunities; lower costs do not imply superior returns."
            ),
            falsifiable_prediction=(
                "Under identical commission and slippage assumptions on predeclared "
                "independent data, a turnover-control-only variant lowers both "
                "turnover and execution cost; failure on either falsifies the claim."
            ),
            allowed_future_changes=(
                "one predeclared turnover-control rule",
                "a new governed StrategyVersion after separate authorization",
            ),
            forbidden_posthoc_changes=common_forbidden
            + ("lower the assumed commission or slippage to manufacture improvement",),
            required_dataset_properties=common_dataset,
            required_metrics=common_metrics,
            status=HypothesisStatus.PROPOSED,
        ),
        ResearchHypothesis.create(
            statement=(
                "Holding continuity may increase incidental dividend entitlement, but "
                "economic carry should remain an accounting outcome rather than a "
                "return-optimization target."
            ),
            mechanism=ResearchMechanism.ECONOMIC_CARRY,
            evidence_source=evidence(
                "strategy captured 2 of 4 scheduled dividend entitlements",
                "benchmark captured 4 of 4 scheduled dividend entitlements",
            ),
            potential_benefit=(
                "More continuous holdings may capture more already-scheduled economic "
                "carry when the position otherwise remains justified."
            ),
            potential_downside=(
                "Holding for entitlement can add market exposure and losses larger "
                "than the dividend; dividend capture is not guaranteed excess return."
            ),
            falsifiable_prediction=(
                "On predeclared independent data, a continuity-only variant increases "
                "entitlement continuity without any post hoc ex-date targeting; no "
                "increase in continuity falsifies the mechanism claim."
            ),
            allowed_future_changes=(
                "one predeclared holding-continuity rule that cannot inspect future "
                "corporate actions",
                "a new governed StrategyVersion after separate authorization",
            ),
            forbidden_posthoc_changes=common_forbidden
            + (
                "target observed dividend dates or optimize dividend income or returns",
            ),
            required_dataset_properties=common_dataset
            + ("authoritative frozen corporate-action facts",),
            required_metrics=common_metrics + ("dividend_entitlement_continuity",),
            status=HypothesisStatus.PROPOSED,
        ),
    )


def design_offline() -> dict[str, object]:
    """Build, persist, and reload design-only research facts."""
    os.environ.pop("QUANTOS_ALPHA_VANTAGE_API_KEY", None)
    os.environ.pop("QUANTOS_TIINGO_API_TOKEN", None)
    manifest = _manifest_metadata()
    require_no_local_price_metadata(manifest, 2027)
    _confirm_2026_provenance(manifest)

    formal = StrictHoldoutExecutionArtifactStore(
        RESEARCH_ROOT / "m1-14"
    ).load_formal_result()
    attribution = HoldoutAttributionArtifactStore(RESEARCH_ROOT / "m1-15").load()
    if formal.result_hash != EXPECTED_FORMAL_RESULT_HASH:
        raise RuntimeError("M1-14 Formal Result authority changed.")
    if attribution.formal_result_hash != formal.result_hash:
        raise RuntimeError("M1-15 attribution is not bound to M1-14.")
    if attribution.attribution_hash != EXPECTED_ATTRIBUTION_HASH:
        raise RuntimeError("M1-15 Attribution authority changed.")

    development, validation, future_holdout = _datasets()
    hypotheses = _hypotheses(
        formal_result_hash=formal.result_hash,
        attribution_hash=attribution.attribution_hash,
    )
    experiments = tuple(
        FutureResearchExperimentTemplate.create(
            hypothesis_hash=hypothesis.hypothesis_hash,
            independent_variable=hypothesis.mechanism,
            fixed_variables=FIXED_VARIABLES,
            required_dataset=development,
            anti_leakage_rules=ANTI_LEAKAGE_RULES,
        )
        for hypothesis in hypotheses
    )
    ledger = ResearchHypothesisLedger.create(
        formal_result_hash=formal.result_hash,
        attribution_hash=attribution.attribution_hash,
        hypotheses=hypotheses,
        experiments=experiments,
        development_dataset=development,
        validation_dataset=validation,
        future_strict_holdout=future_holdout,
        contamination_map=_contamination_map(),
    )
    store = ResearchHypothesisArtifactStore(OUTPUT_ROOT)
    artifact_path = store.write(ledger)
    if store.load() != ledger:
        raise RuntimeError("Hypothesis Ledger disk reload is not deterministic.")
    return {
        "artifact": artifact_path.relative_to(ROOT).as_posix(),
        "formal_result_hash": ledger.formal_result_hash,
        "attribution_hash": ledger.attribution_hash,
        "hypothesis_hashes": [item.hypothesis_hash for item in ledger.hypotheses],
        "ledger_hash": ledger.ledger_hash,
        "hypothesis_count": len(ledger.hypotheses),
        "hypothesis_statuses": [item.status.value for item in ledger.hypotheses],
        "future_sequence": [item.value for item in ledger.future_sequence],
        "year_statuses": {
            str(item.year): f"{item.data_state.value} / {item.observation_state.value}"
            for item in ledger.contamination_map.years
        },
        "future_strict_holdout_candidate": 2027,
        "provider_calls": ledger.side_effects.provider_calls,
        "backtest_run_delta": ledger.side_effects.backtest_run_delta,
        "metrics_delta": ledger.side_effects.metrics_delta,
        "snapshot_delta": ledger.side_effects.snapshot_delta,
        "governance_delta": ledger.side_effects.governance_delta,
        "production_fact_delta": ledger.side_effects.production_fact_delta,
    }


if __name__ == "__main__":
    print(json.dumps(design_offline(), indent=2))
