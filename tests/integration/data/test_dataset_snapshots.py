"""Real Parquet Snapshot creation, reproducibility, and security tests."""

import asyncio
import hashlib
import json
import os
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from quantos.core.enums import AdjustmentType, Timeframe
from quantos.core.models import AdjustmentFactor, Bar, Instrument
from quantos.data import HistoricalBarsRequest, TradingCalendarRequest
from quantos.data.providers import ParquetDataProvider
from quantos.data.reference import (
    InstrumentReferenceService,
    LocalAdjustmentFactorStore,
    LocalTradingCalendarStore,
)
from quantos.data.snapshot import (
    DatasetComponentType,
    DatasetSnapshot,
    DatasetSnapshotBuilder,
    DatasetSnapshotError,
    DatasetSnapshotRequest,
    DatasetSnapshotStore,
    InstrumentKey,
    SnapshotDataNotAvailableError,
    SnapshotDataProvider,
    SnapshotScopeError,
    SnapshotValidationIssueType,
    compute_snapshot_hash,
)
from quantos.data.storage import LocalBarStore
from tests.unit.data.reference_helpers import (
    MemoryInstrumentRepository,
    make_reference_instrument,
    make_reference_session,
)

BAR_TIME = datetime(2026, 1, 5, 2, tzinfo=timezone.utc)
START = datetime(2026, 1, 5, tzinfo=timezone.utc)
END = datetime(2026, 1, 7, tzinfo=timezone.utc)
SOURCE = "synthetic-snapshot"


def bar() -> Bar:
    return Bar(
        symbol="TEST_A",
        exchange="TESTEX",
        timestamp=BAR_TIME,
        open=Decimal("100"),
        high=Decimal("110"),
        low=Decimal("90"),
        close=Decimal("105"),
        volume=Decimal("1000"),
        timeframe=Timeframe.ONE_DAY,
    )


def factor(
    instrument: Instrument,
    adjustment: AdjustmentType,
    value: str,
    effective_date: date,
) -> AdjustmentFactor:
    return AdjustmentFactor(
        factor_id=uuid4(),
        instrument_id=instrument.instrument_id,
        symbol=instrument.symbol,
        exchange=instrument.exchange,
        effective_date=effective_date,
        adjustment_type=adjustment,
        factor=Decimal(value),
        source=SOURCE,
    )


def snapshot_request(
    adjustment: AdjustmentType = AdjustmentType.NONE,
    **changes: object,
) -> DatasetSnapshotRequest:
    values: dict[str, object] = {
        "name": "snapshot A",
        "description": "synthetic reproducibility fixture",
        "created_by": "test-suite",
        "instruments": (InstrumentKey(symbol="TEST_A", exchange="TESTEX"),),
        "start": START,
        "end": END,
        "timeframe": Timeframe.ONE_DAY,
        "adjustment": adjustment,
    }
    values.update(changes)
    return DatasetSnapshotRequest.model_validate(values)


class Fixture:
    def __init__(
        self,
        root: Path,
        *,
        adjustment: AdjustmentType = AdjustmentType.NONE,
        include_instrument: bool = True,
        include_bar: bool = True,
        include_calendar: bool = True,
        include_factor: bool = True,
    ) -> None:
        self.instrument = make_reference_instrument(
            instrument_id=UUID("00000000-0000-0000-0000-000000000016")
        ).model_copy(update={"name": "Version A"})
        instruments = (self.instrument,) if include_instrument else ()
        self.repository = MemoryInstrumentRepository(instruments)
        self.instrument_service = InstrumentReferenceService(self.repository)
        self.bars = LocalBarStore(root)
        self.calendar = LocalTradingCalendarStore(root)
        self.factors = LocalAdjustmentFactorStore(root)
        self.snapshots = DatasetSnapshotStore(root)
        if include_bar:
            asyncio.run(self.bars.write_bars((bar(),), source=SOURCE))
        if include_calendar:
            asyncio.run(
                self.calendar.write_sessions(
                    (make_reference_session(date(2026, 1, 5)),),
                    source=SOURCE,
                )
            )
        if adjustment is not AdjustmentType.NONE and include_factor:
            asyncio.run(
                self.factors.write_adjustment_factors(
                    (
                        factor(
                            self.instrument,
                            adjustment,
                            "0.5" if adjustment is AdjustmentType.FORWARD else "1.25",
                            date(2025, 12, 31),
                        ),
                        factor(
                            self.instrument,
                            adjustment,
                            "0.6" if adjustment is AdjustmentType.FORWARD else "1.5",
                            date(2026, 1, 6),
                        ),
                    ),
                    source=SOURCE,
                )
            )
        self.builder = DatasetSnapshotBuilder(
            bar_store=self.bars,
            calendar_store=self.calendar,
            instrument_reference=self.instrument_service,
            factor_store=self.factors,
            snapshot_store=self.snapshots,
        )

    def create(
        self, adjustment: AdjustmentType = AdjustmentType.NONE, **changes: object
    ) -> DatasetSnapshot:
        return asyncio.run(self.builder.create(snapshot_request(adjustment, **changes)))


def bars_request(
    adjustment: AdjustmentType = AdjustmentType.NONE,
    **changes: object,
) -> HistoricalBarsRequest:
    values: dict[str, object] = {
        "symbols": ("TEST_A",),
        "exchange": "TESTEX",
        "start": START,
        "end": END,
        "timeframe": Timeframe.ONE_DAY,
        "adjustment": adjustment,
    }
    values.update(changes)
    return HistoricalBarsRequest.model_validate(values)


def test_none_snapshot_creates_valid_immutable_files_and_provider(
    tmp_path: Path,
) -> None:
    fixture = Fixture(tmp_path)
    snapshot = fixture.create()
    provider = SnapshotDataProvider(snapshot.snapshot_id, fixture.snapshots)

    result = asyncio.run(provider.get_bars(bars_request()))
    instrument = asyncio.run(provider.get_instrument("TEST_A", "TESTEX"))
    calendar = asyncio.run(
        provider.get_trading_calendar(
            TradingCalendarRequest(
                exchange="TESTEX", start=date(2026, 1, 5), end=date(2026, 1, 5)
            )
        )
    )
    directory = tmp_path / "snapshots" / str(snapshot.snapshot_id)

    assert result.bars == (bar(),)
    assert instrument == fixture.instrument
    manifest = json.loads((tmp_path / "reference" / "manifest.json").read_text())
    assert manifest["manifest_version"] == 2

    assert len(calendar.sessions) == 1
    assert fixture.snapshots.validate(snapshot.snapshot_id).valid
    assert fixture.snapshots.exists(snapshot.snapshot_id)
    assert fixture.snapshots.list() == (snapshot,)
    assert (directory / "snapshot.json").is_file()
    assert (directory / "instruments.json").is_file()
    assert not any(
        item.component_type is DatasetComponentType.ADJUSTMENT_FACTOR_FILE
        for item in snapshot.components
    )


@pytest.mark.parametrize(
    ("adjustment", "expected"),
    [
        (AdjustmentType.FORWARD, Decimal("50.0")),
        (AdjustmentType.BACKWARD, Decimal("125.00")),
    ],
)
def test_adjusted_snapshots_use_explicit_pre_start_factor_and_no_future(
    tmp_path: Path, adjustment: AdjustmentType, expected: Decimal
) -> None:
    fixture = Fixture(tmp_path, adjustment=adjustment)
    snapshot = fixture.create(adjustment)
    provider = SnapshotDataProvider(snapshot.snapshot_id, fixture.snapshots)

    result = asyncio.run(provider.get_bars(bars_request(adjustment)))

    assert result.bars[0].open == expected
    assert result.bars[0].volume == bar().volume
    assert any(
        item.component_type is DatasetComponentType.ADJUSTMENT_FACTOR_FILE
        and item.year == 2025
        for item in snapshot.components
    )


@pytest.mark.parametrize(
    ("include_instrument", "include_bar", "include_calendar"),
    [
        (False, True, True),
        (True, False, True),
        (True, True, False),
    ],
)
def test_builder_fails_closed_when_required_data_is_missing(
    tmp_path: Path,
    include_instrument: bool,
    include_bar: bool,
    include_calendar: bool,
) -> None:
    fixture = Fixture(
        tmp_path,
        include_instrument=include_instrument,
        include_bar=include_bar,
        include_calendar=include_calendar,
    )

    with pytest.raises(SnapshotDataNotAvailableError):
        fixture.create()
    assert not (tmp_path / "snapshots").exists()


def test_adjusted_builder_requires_effective_factor(tmp_path: Path) -> None:
    fixture = Fixture(
        tmp_path,
        adjustment=AdjustmentType.FORWARD,
        include_factor=False,
    )

    with pytest.raises(SnapshotDataNotAvailableError):
        fixture.create(AdjustmentType.FORWARD)


@pytest.mark.parametrize(
    "query",
    [
        bars_request(symbols=("OTHER",)),
        bars_request(exchange="OTHER"),
        bars_request(timeframe=Timeframe.ONE_HOUR),
        bars_request(adjustment=AdjustmentType.FORWARD),
        bars_request(start=START - timedelta(seconds=1)),
        bars_request(end=END + timedelta(seconds=1)),
    ],
)
def test_provider_rejects_every_scope_escape(
    tmp_path: Path, query: HistoricalBarsRequest
) -> None:
    fixture = Fixture(tmp_path)
    provider = SnapshotDataProvider(fixture.create().snapshot_id, fixture.snapshots)

    with pytest.raises(SnapshotScopeError):
        asyncio.run(provider.get_bars(query))


def test_same_dataset_different_snapshot_metadata_has_same_content_hash(
    tmp_path: Path,
) -> None:
    fixture = Fixture(tmp_path)

    first = fixture.create()
    second = fixture.create(
        name="snapshot B",
        description="different metadata",
        created_by="human:user",
    )

    assert first.snapshot_id != second.snapshot_id
    assert first.snapshot_hash == second.snapshot_hash


def test_current_calendar_update_does_not_change_old_snapshot(tmp_path: Path) -> None:
    fixture = Fixture(tmp_path)
    snapshot = fixture.create()
    snapshot_provider = SnapshotDataProvider(snapshot.snapshot_id, fixture.snapshots)
    current_provider = ParquetDataProvider(
        fixture.bars, fixture.calendar, fixture.instrument_service
    )
    old_file = next(
        item
        for item in snapshot.components
        if item.component_type is DatasetComponentType.TRADING_CALENDAR_FILE
    )
    asyncio.run(
        fixture.calendar.write_sessions(
            (make_reference_session(date(2026, 1, 6)),), source=SOURCE
        )
    )
    request = TradingCalendarRequest(
        exchange="TESTEX", start=date(2026, 1, 5), end=date(2026, 1, 6)
    )

    current = asyncio.run(current_provider.get_trading_calendar(request))
    frozen = asyncio.run(snapshot_provider.get_trading_calendar(request))

    assert len(current.sessions) == 2
    assert len(frozen.sessions) == 1
    assert fixture.snapshots.component_path(old_file).is_file()


def test_current_factor_update_does_not_change_old_snapshot(tmp_path: Path) -> None:
    fixture = Fixture(tmp_path, adjustment=AdjustmentType.FORWARD)
    snapshot = fixture.create(AdjustmentType.FORWARD)
    frozen_provider = SnapshotDataProvider(snapshot.snapshot_id, fixture.snapshots)
    asyncio.run(
        fixture.factors.write_adjustment_factors(
            (
                factor(
                    fixture.instrument,
                    AdjustmentType.FORWARD,
                    "0.6",
                    date(2026, 1, 2),
                ),
            ),
            source=SOURCE,
        )
    )
    current_provider = ParquetDataProvider(
        fixture.bars,
        fixture.calendar,
        fixture.instrument_service,
        fixture.factors,
    )

    current = asyncio.run(
        current_provider.get_bars(bars_request(AdjustmentType.FORWARD))
    )
    frozen = asyncio.run(frozen_provider.get_bars(bars_request(AdjustmentType.FORWARD)))

    assert current.bars[0].open == Decimal("60.0")
    assert frozen.bars[0].open == Decimal("50.0")


def test_snapshot_instrument_is_independent_of_current_registry(tmp_path: Path) -> None:
    fixture = Fixture(tmp_path)
    snapshot = fixture.create()
    fixture.repository.instruments.clear()
    provider = SnapshotDataProvider(snapshot.snapshot_id, fixture.snapshots)

    found = asyncio.run(provider.get_instrument("TEST_A", "TESTEX"))

    assert found is not None and found.name == "Version A"


@pytest.mark.parametrize("target", ["bar", "instrument", "snapshot"])
def test_tampering_is_detected_and_provider_fails_closed(
    tmp_path: Path, target: str
) -> None:
    fixture = Fixture(tmp_path)
    snapshot = fixture.create()
    directory = tmp_path / "snapshots" / str(snapshot.snapshot_id)
    if target == "bar":
        component = next(
            item
            for item in snapshot.components
            if item.component_type is DatasetComponentType.BAR_FILE
        )
        fixture.snapshots.component_path(component).write_bytes(b"tampered")
    elif target == "instrument":
        (directory / "instruments.json").write_text("{}", encoding="utf-8")
    else:
        path = directory / "snapshot.json"
        document = json.loads(path.read_text(encoding="utf-8"))
        document["components"][0]["content_hash"] = "f" * 64
        path.write_text(json.dumps(document), encoding="utf-8")

    report = fixture.snapshots.validate(snapshot.snapshot_id)

    assert not report.valid
    with pytest.raises(Exception, match="validation failed closed"):
        SnapshotDataProvider(snapshot.snapshot_id, fixture.snapshots)


def test_missing_old_file_never_falls_back_to_new_active_file(tmp_path: Path) -> None:
    fixture = Fixture(tmp_path)
    snapshot = fixture.create()
    old = next(
        item
        for item in snapshot.components
        if item.component_type is DatasetComponentType.TRADING_CALENDAR_FILE
    )
    asyncio.run(
        fixture.calendar.write_sessions(
            (make_reference_session(date(2026, 1, 6)),), source=SOURCE
        )
    )
    fixture.snapshots.component_path(old).unlink()

    report = fixture.snapshots.validate(snapshot.snapshot_id)

    assert not report.valid
    assert any(
        issue.issue_type is SnapshotValidationIssueType.FILE_MISSING
        for issue in report.issues
    )


def test_symlink_escape_is_rejected(tmp_path: Path) -> None:
    fixture = Fixture(tmp_path)
    snapshot = fixture.create()
    component = next(
        item
        for item in snapshot.components
        if item.component_type is DatasetComponentType.BAR_FILE
    )
    path = fixture.snapshots.component_path(component)
    outside = tmp_path.parent / f"outside-{uuid4()}.parquet"
    outside.write_bytes(path.read_bytes())
    path.unlink()
    path.symlink_to(outside)

    report = fixture.snapshots.validate(snapshot.snapshot_id)

    assert not report.valid
    assert any(
        issue.issue_type is SnapshotValidationIssueType.UNSAFE_PATH
        for issue in report.issues
    )
    outside.unlink()


def test_unknown_snapshot_schema_version_fails_closed(tmp_path: Path) -> None:
    fixture = Fixture(tmp_path)
    snapshot = fixture.create()
    path = tmp_path / "snapshots" / str(snapshot.snapshot_id) / "snapshot.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    document["schema_version"] = 999
    path.write_text(json.dumps(document), encoding="utf-8")

    assert not fixture.snapshots.validate(snapshot.snapshot_id).valid


def test_final_move_failure_leaves_no_half_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fixture = Fixture(tmp_path)
    original = os.replace

    def fail_final_move(source: str | Path, destination: str | Path) -> None:
        source_path = Path(source)
        destination_path = Path(destination)
        if (
            source_path.parent.name == ".staging"
            and destination_path.parent.name == "snapshots"
        ):
            raise OSError("injected final move failure")
        original(source, destination)

    monkeypatch.setattr("quantos.data.snapshot.store.os.replace", fail_final_move)

    with pytest.raises(Exception, match="atomically"):
        fixture.create()
    snapshots_root = tmp_path / "snapshots"
    assert not any(
        candidate.name != ".staging" for candidate in snapshots_root.iterdir()
    )


def test_provenance_contains_only_pinned_snapshot_identity(tmp_path: Path) -> None:
    fixture = Fixture(tmp_path)
    snapshot = fixture.create()

    provenance = fixture.snapshots.provenance(snapshot.snapshot_id)

    assert provenance.snapshot_id == snapshot.snapshot_id
    assert provenance.snapshot_hash == snapshot.snapshot_hash
    assert provenance.instrument_fingerprint == (
        snapshot.instrument_fingerprint.fingerprint
    )
    assert provenance.source_components == snapshot.components


def test_instrument_fingerprint_tamper_is_detected_even_if_hashes_are_rewritten(
    tmp_path: Path,
) -> None:
    fixture = Fixture(tmp_path)
    snapshot = fixture.create()
    directory = tmp_path / "snapshots" / str(snapshot.snapshot_id)
    instruments_path = directory / "instruments.json"
    instrument_document = json.loads(instruments_path.read_text(encoding="utf-8"))
    instrument_document["instruments"][0]["name"] = "Tampered"
    payload = json.dumps(
        instrument_document,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    instruments_path.write_bytes(payload)

    snapshot_path = directory / "snapshot.json"
    document = json.loads(snapshot_path.read_text(encoding="utf-8"))
    instrument_component = next(
        item
        for item in document["components"]
        if item["component_type"] == DatasetComponentType.INSTRUMENT_MASTER.value
    )
    instrument_component["content_hash"] = hashlib.sha256(payload).hexdigest()
    model = DatasetSnapshot.model_validate(
        {key: value for key, value in document.items() if key != "schema"}
    )
    document["snapshot_hash"] = compute_snapshot_hash(
        scope=model.scope,
        components=model.components,
    )
    snapshot_path.write_text(json.dumps(document), encoding="utf-8")

    report = fixture.snapshots.validate(snapshot.snapshot_id)

    assert not report.valid
    assert any(
        issue.issue_type is SnapshotValidationIssueType.INSTRUMENT_FINGERPRINT_MISMATCH
        for issue in report.issues
    )


def test_snapshot_json_write_failure_cleans_staging_and_final_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fixture = Fixture(tmp_path)

    def fail_write(path: Path, payload: bytes) -> None:
        raise OSError("injected JSON write failure")

    monkeypatch.setattr(fixture.snapshots, "_write_bytes_atomic", fail_write)

    with pytest.raises(DatasetSnapshotError, match="atomically"):
        fixture.create()
    snapshots_root = tmp_path / "snapshots"
    assert not snapshots_root.exists() or not any(
        candidate.name != ".staging" for candidate in snapshots_root.iterdir()
    )


def test_snapshot_root_symlink_is_rejected(tmp_path: Path) -> None:
    fixture = Fixture(tmp_path)
    outside = tmp_path.parent / f"outside-snapshots-{uuid4()}"
    outside.mkdir()
    (tmp_path / "snapshots").symlink_to(outside, target_is_directory=True)

    with pytest.raises(DatasetSnapshotError, match="symbolic link"):
        fixture.create()
    assert not tuple(outside.iterdir())
    outside.rmdir()


def test_builder_does_not_pin_unrelated_physical_bar_file(tmp_path: Path) -> None:
    fixture = Fixture(tmp_path)
    unrelated = bar().model_copy(
        update={
            "symbol": "TEST_B",
            "timestamp": BAR_TIME + timedelta(minutes=1),
        }
    )
    asyncio.run(fixture.bars.write_bars((unrelated,), source=SOURCE))

    snapshot = fixture.create()
    bar_components = tuple(
        item
        for item in snapshot.components
        if item.component_type is DatasetComponentType.BAR_FILE
    )
    provider = SnapshotDataProvider(snapshot.snapshot_id, fixture.snapshots)
    selected = asyncio.run(provider.get_bars(bars_request()))

    assert len(bar_components) == 1
    assert selected.bars == (bar(),)
    with pytest.raises(SnapshotScopeError):
        asyncio.run(
            provider.get_bars(
                bars_request(
                    symbols=("TEST_B",),
                    start=BAR_TIME,
                    end=BAR_TIME + timedelta(hours=1),
                )
            )
        )
