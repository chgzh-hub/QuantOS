"""Governed baseline research experiment contracts and orchestration."""

from quantos.research.comparison import (
    compare_research_metrics,
    compute_experiment_input_hash,
    compute_experiment_result_hash,
)
from quantos.research.exceptions import (
    ResearchExperimentError,
    ResearchExperimentExecutionError,
    ResearchExperimentValidationError,
)
from quantos.research.models import (
    ResearchComparison,
    ResearchCountComparison,
    ResearchExperiment,
    ResearchExperimentResult,
    ResearchExperimentStatus,
    ResearchMetricComparison,
)
from quantos.research.service import ResearchExperimentService

__all__ = [
    "ResearchComparison",
    "ResearchCountComparison",
    "ResearchExperiment",
    "ResearchExperimentError",
    "ResearchExperimentExecutionError",
    "ResearchExperimentResult",
    "ResearchExperimentService",
    "ResearchExperimentStatus",
    "ResearchExperimentValidationError",
    "ResearchMetricComparison",
    "compare_research_metrics",
    "compute_experiment_input_hash",
    "compute_experiment_result_hash",
]
