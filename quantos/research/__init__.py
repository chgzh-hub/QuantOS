"""Governed baseline and chronological research experiment contracts."""

from quantos.research.comparison import (
    compare_research_metrics,
    compute_experiment_input_hash,
    compute_experiment_result_hash,
)
from quantos.research.cost_stress_hashing import (
    compute_cost_stress_input_hash,
    compute_cost_stress_result_hash,
)
from quantos.research.cost_stress_models import (
    CostDegradationFacts,
    CostScenarioResult,
    CostStressSplitResult,
    ExecutionCostFacts,
    ResearchCostRobustnessSummary,
    ResearchCostRun,
    ResearchCostScenario,
    ResearchCostScenarioSet,
    ResearchCostScenarioType,
    ResearchCostStressExperiment,
    ResearchCostStressResult,
    compute_cost_degradation,
    compute_cost_scenario_hash,
)
from quantos.research.cost_stress_service import ResearchCostStressExperimentService
from quantos.research.exceptions import (
    ResearchDatasetPlanError,
    ResearchExperimentError,
    ResearchExperimentExecutionError,
    ResearchExperimentValidationError,
    ResearchProtocolError,
    ResearchSplitError,
    ResearchWarmupInsufficientError,
)
from quantos.research.models import (
    ResearchComparison,
    ResearchCountComparison,
    ResearchExperiment,
    ResearchExperimentResult,
    ResearchExperimentStatus,
    ResearchMetricComparison,
)
from quantos.research.service import GovernedResearchPair, ResearchExperimentService
from quantos.research.snapshots import DatasetSnapshotSlicer, WarmupRangeResolver
from quantos.research.validation_hashing import (
    compute_validation_input_hash,
    compute_validation_result_hash,
)
from quantos.research.validation_models import (
    ResearchBacktestSettings,
    ResearchDatasetPlan,
    ResearchRobustnessSummary,
    ResearchSplitConfig,
    ResearchSplitRun,
    ResearchSplitType,
    ResearchTimeSplit,
    ResearchValidationExperiment,
    ResearchValidationResult,
    SplitResearchResult,
    SplitSnapshotReference,
    compute_research_plan_hash,
)
from quantos.research.validation_service import ResearchValidationExperimentService

__all__ = [
    "CostDegradationFacts",
    "CostScenarioResult",
    "CostStressSplitResult",
    "DatasetSnapshotSlicer",
    "ExecutionCostFacts",
    "GovernedResearchPair",
    "ResearchBacktestSettings",
    "ResearchComparison",
    "ResearchCostRobustnessSummary",
    "ResearchCostRun",
    "ResearchCostScenario",
    "ResearchCostScenarioSet",
    "ResearchCostScenarioType",
    "ResearchCostStressExperiment",
    "ResearchCostStressExperimentService",
    "ResearchCostStressResult",
    "ResearchCountComparison",
    "ResearchDatasetPlan",
    "ResearchDatasetPlanError",
    "ResearchExperiment",
    "ResearchExperimentError",
    "ResearchExperimentExecutionError",
    "ResearchExperimentResult",
    "ResearchExperimentService",
    "ResearchExperimentStatus",
    "ResearchExperimentValidationError",
    "ResearchMetricComparison",
    "ResearchProtocolError",
    "ResearchRobustnessSummary",
    "ResearchSplitConfig",
    "ResearchSplitError",
    "ResearchSplitRun",
    "ResearchSplitType",
    "ResearchTimeSplit",
    "ResearchValidationExperiment",
    "ResearchValidationExperimentService",
    "ResearchValidationResult",
    "ResearchWarmupInsufficientError",
    "SplitResearchResult",
    "SplitSnapshotReference",
    "WarmupRangeResolver",
    "compare_research_metrics",
    "compute_cost_degradation",
    "compute_cost_scenario_hash",
    "compute_cost_stress_input_hash",
    "compute_cost_stress_result_hash",
    "compute_experiment_input_hash",
    "compute_experiment_result_hash",
    "compute_research_plan_hash",
    "compute_validation_input_hash",
    "compute_validation_result_hash",
]
