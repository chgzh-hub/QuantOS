"""Parent-only Dataset Snapshot slicing and base-bound warmup resolution."""

from __future__ import annotations

from uuid import UUID, uuid5

from quantos.data.contracts import HistoricalBarsRequest
from quantos.data.exceptions import DataNotAvailableError
from quantos.data.snapshot import (
    DatasetComponentType,
    DatasetSnapshot,
    DatasetSnapshotRequest,
    DatasetSnapshotStore,
    InstrumentMasterFingerprint,
    SnapshotAlreadyExistsError,
    SnapshotDataProvider,
)
from quantos.data.snapshot.exceptions import DatasetSnapshotError
from quantos.data.snapshot.hashing import (
    compute_snapshot_hash,
    instrument_component,
)
from quantos.data.snapshot.models import DatasetSnapshot as SnapshotModel
from quantos.research.exceptions import (
    ResearchDatasetPlanError,
    ResearchSplitError,
    ResearchWarmupInsufficientError,
)
from quantos.research.validation_models import (
    ResearchDatasetPlan,
    ResearchSplitConfig,
    ResearchTimeSplit,
    SplitSnapshotReference,
)


class WarmupRangeResolver:
    """Resolve N prior Bars per Instrument from one validated Base Snapshot."""

    def __init__(self, snapshot_store: DatasetSnapshotStore) -> None:
        self._store = snapshot_store

    async def resolve(
        self,
        *,
        base_snapshot_id: UUID,
        split: ResearchTimeSplit,
        warmup_bars: int,
    ) -> ResearchSplitConfig:
        try:
            base = self._store.require_valid(base_snapshot_id)
        except DatasetSnapshotError as error:
            raise ResearchDatasetPlanError(
                "Base Dataset Snapshot failed validation."
            ) from error
        if split.start < base.scope.start or split.end > base.scope.end:
            raise ResearchSplitError(
                "Research split is outside the Base Snapshot scope."
            )
        if type(warmup_bars) is not int:
            raise ResearchDatasetPlanError(
                "Warmup Bar count must be an integer."
            )
        if warmup_bars < 0:
            raise ResearchDatasetPlanError("Warmup Bar count cannot be negative.")
        if warmup_bars == 0:
            return ResearchSplitConfig(
                split_type=split.split_type,
                warmup_start=split.start,
                evaluation_start=split.start,
                evaluation_end=split.end,
            )
        if split.start <= base.scope.start:
            raise ResearchWarmupInsufficientError(
                "Base Snapshot has insufficient pre-evaluation warmup Bars."
            )
        provider = SnapshotDataProvider(base_snapshot_id, self._store)
        starts = []
        try:
            for key in base.scope.instruments:
                result = await provider.get_bars(
                    HistoricalBarsRequest(
                        symbols=(key.symbol,),
                        exchange=key.exchange,
                        start=base.scope.start,
                        end=split.start,
                        timeframe=base.scope.timeframe,
                        adjustment=base.scope.adjustment,
                    )
                )
                if len(result.bars) < warmup_bars:
                    raise ResearchWarmupInsufficientError(
                        "An Instrument has insufficient pre-evaluation warmup Bars."
                    )
                starts.append(result.bars[-warmup_bars].timestamp)
        except DataNotAvailableError as error:
            raise ResearchWarmupInsufficientError(
                "Base Snapshot warmup Bars could not be resolved."
            ) from error
        return ResearchSplitConfig(
            split_type=split.split_type,
            warmup_start=min(starts),
            evaluation_start=split.start,
            evaluation_end=split.end,
        )


class DatasetSnapshotSlicer:
    """Create deterministic child manifests using only parent-pinned components."""

    def __init__(self, snapshot_store: DatasetSnapshotStore) -> None:
        self._store = snapshot_store

    def require_plan_base(self, plan: ResearchDatasetPlan) -> DatasetSnapshot:
        try:
            base = self._store.require_valid(plan.base_snapshot_id)
        except DatasetSnapshotError as error:
            raise ResearchDatasetPlanError(
                "Base Dataset Snapshot failed validation."
            ) from error
        if base.snapshot_hash != plan.base_snapshot_hash:
            raise ResearchDatasetPlanError(
                "Research plan Base Snapshot hash is inconsistent."
            )
        if (
            plan.development.start < base.scope.start
            or plan.out_of_sample.end > base.scope.end
        ):
            raise ResearchDatasetPlanError(
                "Research plan falls outside the Base Snapshot scope."
            )
        return base

    def slice(
        self,
        *,
        plan: ResearchDatasetPlan,
        split: ResearchTimeSplit,
        split_config: ResearchSplitConfig,
    ) -> SplitSnapshotReference:
        base = self.require_plan_base(plan)
        if split not in plan.ordered_splits:
            raise ResearchSplitError(
                "Split is not declared by the immutable research plan."
            )
        if split.split_type is not split_config.split_type:
            raise ResearchSplitError("Split type and warmup config differ.")
        if (
            split.start != split_config.evaluation_start
            or split.end != split_config.evaluation_end
        ):
            raise ResearchSplitError("Split evaluation boundaries changed.")
        if (
            split_config.warmup_start < base.scope.start
            or split_config.evaluation_end > base.scope.end
        ):
            raise ResearchSplitError("Child Snapshot scope escapes its parent.")

        identity = (
            f"{base.snapshot_hash}:{split.split_type.value}:"
            f"{split_config.warmup_start.isoformat()}:"
            f"{split_config.evaluation_start.isoformat()}:"
            f"{split_config.evaluation_end.isoformat()}"
        )
        snapshot_id = uuid5(base.snapshot_id, identity)
        instruments = self._store.load_instruments(base.snapshot_id)
        request = DatasetSnapshotRequest(
            name=f"{plan.name} [{split.split_type.value}]",
            description="Immutable child scope derived only from its Base Snapshot.",
            created_by=plan.created_by,
            instruments=base.scope.instruments,
            start=split_config.warmup_start,
            end=split_config.evaluation_end,
            timeframe=base.scope.timeframe,
            adjustment=base.scope.adjustment,
        )
        parent_components = tuple(
            item
            for item in base.components
            if item.component_type is not DatasetComponentType.INSTRUMENT_MASTER
        )
        frozen_instruments = instrument_component(
            snapshot_id=snapshot_id,
            instruments=instruments,
        ).model_copy(
            update={
                "source": (
                    f"dataset_snapshot:{base.snapshot_id}:frozen-instruments"
                )
            }
        )
        components = tuple(
            sorted(
                (*parent_components, frozen_instruments),
                key=lambda item: (
                    item.component_type.value,
                    item.relative_path,
                    item.content_hash,
                ),
            )
        )
        child = SnapshotModel(
            snapshot_id=snapshot_id,
            name=request.name,
            description=request.description,
            created_by=request.created_by,
            scope=request,
            components=components,
            instrument_fingerprint=InstrumentMasterFingerprint(
                fingerprint=base.instrument_fingerprint.fingerprint,
                record_count=base.instrument_fingerprint.record_count,
                generated_at=base.instrument_fingerprint.generated_at,
            ),
            snapshot_hash=compute_snapshot_hash(
                scope=request,
                components=components,
            ),
        )
        if self._store.exists(snapshot_id):
            stored = self._store.require_valid(snapshot_id)
            if (
                stored.scope != child.scope
                or stored.components != child.components
                or stored.snapshot_hash != child.snapshot_hash
                or stored.instrument_fingerprint != child.instrument_fingerprint
            ):
                raise ResearchSplitError(
                    "Existing child Snapshot conflicts with the research plan."
                )
            child = stored
        else:
            try:
                child = self._store.create(child, instruments)
            except SnapshotAlreadyExistsError:
                child = self._store.require_valid(snapshot_id)
        return SplitSnapshotReference(
            split_type=split.split_type,
            snapshot_id=child.snapshot_id,
            snapshot_hash=child.snapshot_hash,
            parent_snapshot_id=base.snapshot_id,
            parent_snapshot_hash=base.snapshot_hash,
            config=split_config,
        )
