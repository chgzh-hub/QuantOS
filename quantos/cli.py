"""Minimal QuantOS command line interface."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Literal
from uuid import UUID

from quantos.data.snapshot import DatasetSnapshotStore
from quantos.execution.paper_feed_models import FeedInstrument
from quantos.governance.dual_market_candidate import build_m604_candidate
from quantos.governance.dual_market_evidence_verifier import (
    US_REQUIRED_RULE_CATEGORIES,
)
from quantos.governance.us_paper_readiness import (
    DEFAULT_US_GOVERNANCE_EVIDENCE_PATH,
    SanitizedAlpacaSmokeEvidence,
    build_us_paper_review_packet,
    evaluate_us_first_paper_readiness,
    load_and_verify_us_governance_evidence,
)
from quantos.providers.alpaca.adapter import AlpacaCredentials, AlpacaFeedClass
from quantos.providers.alpaca.read_only_validator import (
    AlpacaMarketDataHttpClient,
    AlpacaReadOnlyValidator,
)
from quantos.providers.doctor import (
    ProviderSelection,
    doctor_exit_code,
    provider_doctor,
)
from quantos.providers.qmt.read_only_validator import (
    QmtGatewayHttpClient,
    QmtGatewayReadOnlyValidator,
)
from quantos.providers.smoke import SmokeCheckState
from quantos.services.tsla_strategy_lab import (
    render_tsla_comparison_markdown,
    run_tsla_strategy_comparison,
)
from quantos.services.us_market_observability import (
    DEFAULT_ALPACA_SMOKE_EVIDENCE_PATH,
    inspect_alpaca_smoke_evidence_file,
)
from quantos.services.us_shadow_observer import (
    DEFAULT_US_SHADOW_OBSERVABLES_PATH,
    UsShadowBar,
    UsShadowSmaObserver,
    observe_alpaca_bars,
    write_shadow_observable_snapshot,
)
from quantos.services.us_watchlist_backtest import (
    render_watchlist_backtest_markdown,
    run_us_watchlist_backtest,
)
from quantos.services.us_watchlist_downloader import (
    DEFAULT_US_WATCHLIST_DIR,
    DEFAULT_US_WATCHLIST_SYMBOLS,
    download_us_watchlist_history,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="quantos")
    commands = parser.add_subparsers(dest="command", required=True)
    provider = commands.add_parser("provider", help="provider utilities")
    provider_commands = provider.add_subparsers(dest="provider_command", required=True)
    doctor = provider_commands.add_parser("doctor", help="safe provider inspection")
    doctor.add_argument(
        "--provider",
        choices=tuple(item.value for item in ProviderSelection),
        default=ProviderSelection.ALL.value,
    )
    doctor.add_argument(
        "--smoke",
        action="store_true",
        help="explicitly run configured read-only market-data smoke",
    )
    doctor.add_argument(
        "--write-evidence",
        default=None,
        help="optional path to write sanitized Alpaca smoke evidence JSON",
    )

    preflight = commands.add_parser(
        "preflight", help="offline paper activation preflight status"
    )
    preflight_commands = preflight.add_subparsers(
        dest="preflight_command", required=True
    )
    preflight_status = preflight_commands.add_parser(
        "status", help="display sanitized offline preflight status"
    )
    preflight_status.add_argument(
        "--market",
        choices=("all", "us"),
        default="all",
        help="focus on US-only track (with CN reserved) or full dual-market view",
    )
    preflight_status.add_argument(
        "--alpaca-evidence",
        default=str(DEFAULT_ALPACA_SMOKE_EVIDENCE_PATH),
        help="path to sanitized Alpaca smoke evidence JSON",
    )
    preflight_status.add_argument(
        "--us-evidence",
        default=str(DEFAULT_US_GOVERNANCE_EVIDENCE_PATH),
        help="path to human-verified US metadata and official rule-source JSON",
    )
    preflight_status.add_argument(
        "--write-review-packet",
        default=None,
        help="optional path to write a US-only human governance review packet JSON",
    )

    snapshot = commands.add_parser(
        "snapshot", help="read-only immutable dataset snapshot inspection"
    )
    snapshot_commands = snapshot.add_subparsers(dest="snapshot_command", required=True)
    inspect_cmd = snapshot_commands.add_parser(
        "inspect", help="inspect snapshots and verify immutable manifest integrity"
    )
    inspect_cmd.add_argument(
        "--root",
        required=True,
        help="DataHub root directory containing immutable snapshots",
    )
    inspect_cmd.add_argument(
        "--snapshot-id",
        default=None,
        help="Optional UUID of a single snapshot to validate in detail",
    )

    shadow = commands.add_parser(
        "shadow", help="read-only shadow strategy observation utilities"
    )
    shadow_commands = shadow.add_subparsers(dest="shadow_command", required=True)
    shadow_run = shadow_commands.add_parser(
        "run", help="run deterministic read-only US shadow observation drill"
    )
    shadow_run.add_argument(
        "--market",
        choices=("us",),
        default="us",
        help="target market for read-only shadow drill",
    )
    shadow_run.add_argument(
        "--write-observables",
        default=str(DEFAULT_US_SHADOW_OBSERVABLES_PATH),
        help="path to write read-only strategy observable snapshot JSON",
    )
    shadow_run.add_argument(
        "--live-alpaca",
        action="store_true",
        help="explicitly fetch recent read-only Alpaca bars for SPY/QQQ",
    )
    shadow_run.add_argument(
        "--timeframe",
        choices=("1Day", "1Min"),
        default="1Day",
        help="bar timeframe for shadow observation (default: 1Day)",
    )
    shadow_run.add_argument(
        "--fast-window",
        type=int,
        default=3,
        help="fast SMA window (default: 3)",
    )
    shadow_run.add_argument(
        "--slow-window",
        type=int,
        default=5,
        help="slow SMA window (default: 5)",
    )
    shadow_run.add_argument(
        "--limit",
        type=int,
        default=20,
        help="maximum bars to request per symbol in --live-alpaca mode",
    )

    governance = commands.add_parser(
        "governance", help="offline governance evidence helpers"
    )
    governance_commands = governance.add_subparsers(
        dest="governance_command", required=True
    )
    us_template = governance_commands.add_parser(
        "init-us-evidence-template",
        help="create blank US metadata and official rule-source evidence template",
    )
    us_template.add_argument(
        "--out",
        required=True,
        help="destination JSON path for the blank human-verified US evidence template",
    )
    us_verify = governance_commands.add_parser(
        "verify-us-evidence",
        help="verify human-supplied US metadata and official rule-source JSON",
    )
    us_verify.add_argument(
        "--file",
        default=str(DEFAULT_US_GOVERNANCE_EVIDENCE_PATH),
        help="path to US governance evidence JSON file to verify",
    )

    research = commands.add_parser(
        "research", help="read-only historical market data research utilities"
    )
    research_commands = research.add_subparsers(dest="research_command", required=True)
    fetch_wl = research_commands.add_parser(
        "fetch-us-watchlist",
        help="download raw Alpaca historical bars for predeclared US research stocks",
    )
    fetch_wl.add_argument(
        "--symbols",
        default=",".join(DEFAULT_US_WATCHLIST_SYMBOLS),
        help="comma-separated US ticker symbols (default: 11 predeclared stocks)",
    )
    fetch_wl.add_argument(
        "--start",
        default="2020-01-01",
        help="inclusive start date in YYYY-MM-DD (default: 2020-01-01)",
    )
    fetch_wl.add_argument(
        "--timeframe",
        choices=("1Day", "1Min"),
        default="1Day",
        help="bar timeframe (default: 1Day)",
    )
    fetch_wl.add_argument(
        "--adjustment",
        choices=("raw", "split"),
        default="raw",
        help="price adjustment mode (raw or split; split saved separately)",
    )
    fetch_wl.add_argument(
        "--out-dir",
        default=str(DEFAULT_US_WATCHLIST_DIR),
        help="output directory (default: data/raw/us_watchlist)",
    )

    bt_wl = research_commands.add_parser(
        "backtest-us-watchlist",
        help="run deterministic Decimal-only backtest vs benchmark for US watchlist",
    )
    bt_wl.add_argument(
        "--symbols",
        default=",".join(DEFAULT_US_WATCHLIST_SYMBOLS),
        help="comma-separated US ticker symbols",
    )
    bt_wl.add_argument(
        "--data-dir",
        default=str(DEFAULT_US_WATCHLIST_DIR),
        help="directory containing downloaded US watchlist JSON files",
    )
    bt_wl.add_argument(
        "--adjustment",
        choices=("raw", "split"),
        default="raw",
        help="dataset adjustment series to evaluate (raw or split)",
    )
    bt_wl.add_argument(
        "--initial-cash",
        default="100000",
        help="initial cash per split in USD (Decimal string, default: 100000)",
    )
    bt_wl.add_argument(
        "--slippage-bps",
        default="5",
        help="adverse slippage in basis points (default: 5)",
    )
    bt_wl.add_argument(
        "--commission-bps",
        default="1",
        help="commission in basis points (default: 1)",
    )
    bt_wl.add_argument(
        "--out",
        default=None,
        help="optional path to write the Markdown comparison report",
    )

    cmp_tsla = research_commands.add_parser(
        "compare-tsla",
        help="compare 5 classic/custom strategies vs Buy-and-Hold on TSLA split data",
    )
    cmp_tsla.add_argument(
        "--data-dir",
        default=str(DEFAULT_US_WATCHLIST_DIR),
        help="directory containing TSLA_1Day_split.json",
    )
    cmp_tsla.add_argument(
        "--initial-cash",
        default="100000",
        help="initial cash per split in USD (default: 100000)",
    )
    cmp_tsla.add_argument(
        "--slippage-bps",
        default="5",
        help="adverse slippage in basis points (default: 5)",
    )
    cmp_tsla.add_argument(
        "--commission-bps",
        default="1",
        help="commission in basis points (default: 1)",
    )
    cmp_tsla.add_argument(
        "--out",
        default=None,
        help="optional path to write Markdown report",
    )
    return parser


def _feed(value: str) -> AlpacaFeedClass:
    mapping = {
        "IEX_LIMITED": AlpacaFeedClass.IEX_LIMITED,
        "SIP_CONSOLIDATED": AlpacaFeedClass.SIP_CONSOLIDATED,
    }
    if value not in mapping:
        raise ValueError("ALPACA_FEED_SELECTION_REQUIRED")
    return mapping[value]


async def _smoke(
    selection: ProviderSelection,
    discovery: object,
    *,
    write_evidence: Path | None = None,
) -> tuple[str, ...]:
    lines: list[str] = []
    if selection in {ProviderSelection.ALPACA, ProviderSelection.ALL}:
        configured = bool(getattr(discovery, "alpaca_configured"))
        if not configured:
            lines.append("Alpaca smoke: NOT_RUN_CONFIGURATION_MISSING")
        else:
            credentials = AlpacaCredentials.from_environment()
            assert credentials is not None
            feed = _feed(os.environ["QUANTOS_ALPACA_FEED"])
            alpaca_client = AlpacaMarketDataHttpClient(
                endpoint=os.environ["QUANTOS_ALPACA_MARKET_DATA_ENDPOINT"],
                feed=feed,
                credentials=credentials,
            )
            report = await AlpacaReadOnlyValidator(
                client=alpaca_client,
                feed=feed,
                clock=lambda: datetime.now(timezone.utc),
            ).validate_report()
            result = report.result
            lines.extend(
                (
                    f"Alpaca auth: {result.authentication.value}",
                    f"Feed: {result.capability}",
                )
            )
            for evidence in report.instrument_evidence:
                availability = (
                    evidence.quote_availability.value
                    if evidence.quote_availability is not None
                    else SmokeCheckState.NOT_RUN.value
                )
                lines.extend(
                    (
                        f"{evidence.symbol} quote parse: {evidence.quote_parse.value}",
                        f"{evidence.symbol} quote usability: {availability}",
                        f"{evidence.symbol} bar: {evidence.bar_parse.value}",
                        f"{evidence.symbol} quote freshness: "
                        f"{evidence.quote_freshness.value}",
                        f"{evidence.symbol} bar freshness: "
                        f"{evidence.bar_freshness.value}",
                        f"{evidence.symbol} mapping: {evidence.mapping.value}",
                    )
                )
            lines.extend(
                (
                    f"Freshness: {result.freshness.value}",
                    f"Mapping: {result.mapping.value}",
                    f"Alpaca smoke: {result.outcome.value}",
                    f"Trading API calls: {result.trading_calls}",
                )
            )
            if result.reason_codes:
                lines.append(f"Alpaca failure: {','.join(result.reason_codes)}")
            if write_evidence is not None:
                checked: list[Literal["SPY", "QQQ"]] = []
                for ev in report.instrument_evidence:
                    if ev.symbol == "SPY":
                        checked.append("SPY")
                    elif ev.symbol == "QQQ":
                        checked.append("QQQ")
                sanitized = SanitizedAlpacaSmokeEvidence(
                    validated_at=result.validated_at,
                    feed_capability=feed,
                    authentication=result.authentication,
                    freshness=result.freshness,
                    mapping=result.mapping,
                    outcome=result.outcome,
                    symbols_checked=tuple(checked),
                    network_calls=result.network_calls,
                    reason_codes=result.reason_codes,
                )
                write_evidence.parent.mkdir(parents=True, exist_ok=True)
                write_evidence.write_text(
                    json.dumps(
                        sanitized.model_dump(mode="json"),
                        indent=2,
                        sort_keys=True,
                    )
                    + "\n",
                    encoding="utf-8",
                )
                lines.append(f"Alpaca sanitized evidence written: {write_evidence}")
    if selection in {ProviderSelection.QMT, ProviderSelection.ALL}:
        configured = bool(getattr(discovery, "qmt_configured"))
        if not configured:
            lines.append("QMT smoke: NOT_RUN_CONFIGURATION_MISSING")
        else:
            identity = UUID(os.environ["QUANTOS_QMT_GATEWAY_ID"])
            qmt_client = QmtGatewayHttpClient(
                host=os.environ["QUANTOS_QMT_GATEWAY_HOST"],
                port=int(os.environ["QUANTOS_QMT_GATEWAY_PORT"]),
                expected_gateway_id=identity,
                security_reference=os.environ[
                    "QUANTOS_QMT_GATEWAY_CREDENTIAL_REFERENCE"
                ],
            )
            result = await QmtGatewayReadOnlyValidator(
                client=qmt_client,
                expected_gateway_id=identity,
                clock=lambda: datetime.now(timezone.utc),
            ).validate()
            lines.extend(
                (
                    f"QMT connectivity: {result.connectivity.value}",
                    f"QMT smoke: {result.outcome.value}",
                    f"Trading API calls: {result.trading_calls}",
                )
            )
    return tuple(lines)


def _preflight_status_lines(
    market: str = "all",
    *,
    alpaca_evidence_path: Path | None = None,
    us_evidence_path: Path | None = None,
    write_review_packet: Path | None = None,
) -> tuple[str, ...]:
    selection = ProviderSelection.ALPACA if market == "us" else ProviderSelection.ALL
    discovery, doctor_lines = provider_doctor(selection)
    evidence_state, loaded_evidence = inspect_alpaca_smoke_evidence_file(
        alpaca_evidence_path
    )
    us_gov = load_and_verify_us_governance_evidence(us_evidence_path)
    smoke_passed = (
        evidence_state.evidence_status == "VALIDATED"
        and evidence_state.outcome == "PASSED"
    )
    blockers: list[str] = []
    if market == "us":
        if evidence_state.evidence_status == "TAMPERED_OR_INVALID":
            blockers.append("ALPACA_SMOKE_EVIDENCE_TAMPERED_OR_INVALID")
        elif not smoke_passed:
            if not discovery.alpaca_configured:
                blockers.append("ALPACA_CONFIGURATION_OR_VALIDATION_PENDING")
            else:
                blockers.append("ALPACA_READ_ONLY_SMOKE_EVIDENCE_MISSING")
        blockers.extend(us_gov.blockers)
        blockers.extend(
            (
                "HUMAN_GOVERNANCE_APPROVAL_ABSENT",
                "PAPER_ACTIVATION_AUTHORITY_ABSENT",
                "PAPER_ENVIRONMENT_DISABLED",
            )
        )
        deduped_blockers = tuple(dict.fromkeys(blockers))
        if smoke_passed:
            evidence_line = (
                f"ALPACA_SMOKE_EVIDENCE: PASSED "
                f"(feed={evidence_state.feed_capability}, "
                f"validated_at={evidence_state.validated_at}, "
                f"hash={evidence_state.evidence_hash})"
            )
        elif evidence_state.evidence_status == "TAMPERED_OR_INVALID":
            evidence_line = (
                f"ALPACA_SMOKE_EVIDENCE: TAMPERED_OR_INVALID "
                f"({evidence_state.error_code})"
            )
        else:
            evidence_line = "ALPACA_SMOKE_EVIDENCE: MISSING"

        us_gov_line = (
            f"US_GOVERNANCE_EVIDENCE: {us_gov.file_status} "
            f"(metadata={'VALIDATED' if us_gov.metadata_validated else 'PENDING'}, "
            f"rules={'VALIDATED' if us_gov.rules_validated else 'PENDING'})"
        )
        lines = [
            "=== QuantOS Paper Preflight Status (US-First / CN-Reserved, Offline) ===",
            "SCOPE_MODE: US_ONLY_CN_RESERVED",
            "US_TRACK_INSTRUMENTS: SPY/ARCX, QQQ/XNAS",
            "CN_TRACK_STATUS: RESERVED_DEFERRED (510300/SSE, 159915/SZSE; "
            "Windows QMT unavailable)",
            evidence_line,
            us_gov_line,
            "PAPER_GOVERNANCE_APPROVED: NO",
            "PAPER_ACTIVATION_AUTHORIZED: NO",
            "PAPER_ENABLED: NO",
            "LIVE_ENABLED: NO",
            "--- US Provider Configuration (Sanitized) ---",
            *doctor_lines,
            f"--- Active US Blockers ({len(deduped_blockers)}) ---",
            *(f"- {code}" for code in deduped_blockers),
        ]
        if write_review_packet is not None:
            from uuid import uuid5

            ns = UUID("407ab934-0dac-4cf5-a6c0-000000000610")
            scope = build_m604_candidate(
                discovery=discovery,
                spy=FeedInstrument(
                    instrument_id=uuid5(ns, "US:SPY:ARCX"),
                    symbol="SPY",
                    exchange="ARCX",
                ),
                qqq=FeedInstrument(
                    instrument_id=uuid5(ns, "US:QQQ:XNAS"),
                    symbol="QQQ",
                    exchange="XNAS",
                ),
            ).scope
            assessment = evaluate_us_first_paper_readiness(
                formal_scope=scope,
                alpaca_smoke=loaded_evidence,
            )
            packet = build_us_paper_review_packet(
                assessment=assessment,
                alpaca_smoke=loaded_evidence,
            )
            write_review_packet.parent.mkdir(parents=True, exist_ok=True)
            write_review_packet.write_text(
                json.dumps(
                    packet.model_dump(mode="json"),
                    indent=2,
                    sort_keys=True,
                )
                + "\n",
                encoding="utf-8",
            )
            lines.append(f"US review packet written: {write_review_packet}")
        return tuple(lines)

    if not discovery.qmt_configured:
        blockers.append("QMT_CONFIGURATION_OR_VALIDATION_PENDING")
    if not discovery.alpaca_configured:
        blockers.append("ALPACA_CONFIGURATION_OR_VALIDATION_PENDING")
    blockers.extend(
        (
            "CANONICAL_INSTRUMENT_VALIDATION_PENDING",
            "MARKET_RULE_SOURCE_VALIDATION_PENDING",
            "HUMAN_GOVERNANCE_APPROVAL_ABSENT",
            "PAPER_ACTIVATION_AUTHORITY_ABSENT",
            "PAPER_ENVIRONMENT_DISABLED",
        )
    )
    lines = [
        "=== QuantOS Paper Preflight Status (Offline) ===",
        "PAPER_GOVERNANCE_APPROVED: NO",
        "PAPER_ACTIVATION_AUTHORIZED: NO",
        "PAPER_ENABLED: NO",
        "LIVE_ENABLED: NO",
        "FORMAL_SCOPE_INSTRUMENTS: 510300/SSE, 159915/SZSE, SPY/ARCX, QQQ/XNAS",
        "--- Provider Configuration (Sanitized) ---",
        *doctor_lines,
        f"--- Active Blockers ({len(blockers)}) ---",
        *(f"- {code}" for code in blockers),
    ]
    return tuple(lines)


def _snapshot_inspect(
    root: Path, snapshot_id: str | None
) -> tuple[int, tuple[str, ...]]:
    store = DatasetSnapshotStore(root)
    if snapshot_id is not None:
        target_id = UUID(snapshot_id)
        report = store.validate(target_id)
        lines = [
            f"Snapshot ID: {target_id}",
            f"Valid: {'YES' if report.valid else 'NO'}",
            f"Issues: {len(report.issues)}",
        ]
        if report.valid:
            snap = store.get(target_id)
            lines.extend(
                (
                    f"Name: {snap.name}",
                    f"Schema Version: {snap.schema_version}",
                    (
                        f"Range: {snap.scope.start.isoformat()} -> "
                        f"{snap.scope.end.isoformat()}"
                    ),
                    f"Instruments: {len(snap.scope.instruments)}",
                    f"Components: {len(snap.components)}",
                    f"Content Hash: {snap.snapshot_hash}",
                )
            )
        else:
            for issue in report.issues:
                lines.append(f"- [{issue.issue_type.value}] {issue.message}")
        return (0 if report.valid else 1), tuple(lines)

    snapshots = store.list()
    if not snapshots:
        return 0, ("Snapshots found: 0",)
    lines = [f"Snapshots found: {len(snapshots)}"]
    all_valid = True
    for snap in snapshots:
        report = store.validate(snap.snapshot_id)
        if not report.valid:
            all_valid = False
        status_label = "VALID" if report.valid else f"INVALID({len(report.issues)})"
        lines.append(
            f"- {snap.snapshot_id} | {snap.name} | {status_label} | "
            f"instruments={len(snap.scope.instruments)} | "
            f"components={len(snap.components)} | "
            f"{snap.scope.start.date()}..{snap.scope.end.date()}"
        )
    return (0 if all_valid else 1), tuple(lines)


def _run_us_shadow_drill(
    out_path: Path,
    *,
    fast_window: int = 3,
    slow_window: int = 5,
) -> tuple[str, ...]:
    observer = UsShadowSmaObserver(
        fast_window=fast_window,
        slow_window=slow_window,
    )
    base_ts = datetime(2026, 12, 23, 14, 30, tzinfo=timezone.utc)
    sample_series: tuple[
        tuple[Literal["SPY", "QQQ"], Literal["ARCX", "XNAS"], tuple[Decimal, ...]],
        ...,
    ] = (
        (
            "SPY",
            "ARCX",
            (
                Decimal("578.50"),
                Decimal("579.20"),
                Decimal("580.10"),
                Decimal("581.40"),
                Decimal("583.20"),
            ),
        ),
        (
            "QQQ",
            "XNAS",
            (
                Decimal("507.10"),
                Decimal("506.40"),
                Decimal("505.00"),
                Decimal("504.20"),
                Decimal("503.80"),
            ),
        ),
    )
    for symbol, exchange, prices in sample_series:
        for idx, price in enumerate(prices):
            observer.observe_bar(
                UsShadowBar(
                    symbol=symbol,
                    exchange=exchange,
                    timestamp=base_ts + timedelta(days=idx),
                    close=price,
                )
            )
    snap = observer.to_runtime_observable_snapshot(
        updated_at=datetime.now(timezone.utc),
        data_source="OFFLINE_DRILL",
        timeframe="1Day",
    )
    written = write_shadow_observable_snapshot(snap, path=out_path)
    return (
        "=== QuantOS US Read-Only Shadow Drill ===",
        "Data source: OFFLINE_DRILL",
        f"Strategy: {snap.strategy_name} v{snap.strategy_version}",
        f"State: {snap.state}",
        f"SPY direction: {snap.observables.get('spy_direction')}",
        f"QQQ direction: {snap.observables.get('qqq_direction')}",
        "Order submitted: NO",
        "Trading API calls: 0",
        f"Observables written: {written}",
    )


async def _run_us_shadow_live_alpaca(
    out_path: Path,
    *,
    timeframe: Literal["1Day", "1Min"] = "1Day",
    fast_window: int = 3,
    slow_window: int = 5,
    limit: int = 20,
) -> tuple[str, ...]:
    discovery, _ = provider_doctor(ProviderSelection.ALPACA)
    if not discovery.alpaca_configured:
        raise RuntimeError("ALPACA_CONFIGURATION_MISSING")
    credentials = AlpacaCredentials.from_environment()
    assert credentials is not None
    feed = _feed(os.environ["QUANTOS_ALPACA_FEED"])
    client = AlpacaMarketDataHttpClient(
        endpoint=os.environ["QUANTOS_ALPACA_MARKET_DATA_ENDPOINT"],
        feed=feed,
        credentials=credentials,
    )
    bars_by_symbol = await client.recent_bars(
        ("SPY", "QQQ"),
        timeframe=timeframe,
        limit=limit,
    )
    snap = observe_alpaca_bars(
        bars_by_symbol,
        fast_window=fast_window,
        slow_window=slow_window,
        timeframe=timeframe,
        updated_at=datetime.now(timezone.utc),
    )
    written = write_shadow_observable_snapshot(snap, path=out_path)
    return (
        "=== QuantOS US Read-Only Shadow Run (Live Alpaca) ===",
        f"Data source: ALPACA_READ_ONLY (feed={feed.value}, timeframe={timeframe})",
        f"Strategy: {snap.strategy_name} v{snap.strategy_version}",
        f"State: {snap.state}",
        f"SPY bars={len(bars_by_symbol.get('SPY', ()))}, "
        f"close={snap.observables.get('spy_close')}, "
        f"fast_sma={snap.observables.get('spy_fast_sma')}, "
        f"slow_sma={snap.observables.get('spy_slow_sma')}, "
        f"direction={snap.observables.get('spy_direction')}",
        f"QQQ bars={len(bars_by_symbol.get('QQQ', ()))}, "
        f"close={snap.observables.get('qqq_close')}, "
        f"fast_sma={snap.observables.get('qqq_fast_sma')}, "
        f"slow_sma={snap.observables.get('qqq_slow_sma')}, "
        f"direction={snap.observables.get('qqq_direction')}",
        f"Network calls: {client.network_calls}",
        "Order submitted: NO",
        "Trading API calls: 0",
        f"Observables written: {written}",
    )


def _write_us_evidence_template(out_path: Path) -> tuple[str, ...]:
    required_categories = sorted(c.value for c in US_REQUIRED_RULE_CATEGORIES)
    template = {
        "schema": "quantos.us_governance_evidence_template.v1",
        "scope_mode": "US_ONLY_CN_RESERVED",
        "note": (
            "Fill in authoritative exchange rulebook document SHA-256 hashes, "
            "effective dates, and verified catalog metadata hashes manually. "
            "Never fabricate hashes or unsourced numeric rule facts."
        ),
        "paper_governance_approved": False,
        "paper_activation_authorized": False,
        "paper_enabled": False,
        "live_enabled": False,
        "instruments": [
            {
                "symbol": "SPY",
                "exchange": "ARCX",
                "market": "US",
                "provider": "ALPACA_MARKET_DATA",
                "metadata_evidence": {
                    "validation_state": "PENDING",
                    "source_identity": None,
                    "observed_metadata_hash": None,
                },
                "rule_source_evidence": {
                    "validation_state": "PENDING",
                    "required_categories": required_categories,
                    "source_identity": "OFFICIAL_RULE_SOURCE_NOT_CONFIGURED",
                    "effective_date": None,
                    "source_document_hash": None,
                    "provider_is_rule_authority": False,
                    "numeric_rule_facts_persisted": False,
                },
            },
            {
                "symbol": "QQQ",
                "exchange": "XNAS",
                "market": "US",
                "provider": "ALPACA_MARKET_DATA",
                "metadata_evidence": {
                    "validation_state": "PENDING",
                    "source_identity": None,
                    "observed_metadata_hash": None,
                },
                "rule_source_evidence": {
                    "validation_state": "PENDING",
                    "required_categories": required_categories,
                    "source_identity": "OFFICIAL_RULE_SOURCE_NOT_CONFIGURED",
                    "effective_date": None,
                    "source_document_hash": None,
                    "provider_is_rule_authority": False,
                    "numeric_rule_facts_persisted": False,
                },
            },
        ],
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(template, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return (
        f"US evidence template written: {out_path}",
        "Validation state: PENDING (manual authoritative provenance required)",
    )


def _verify_us_evidence_file(path: Path) -> tuple[int, tuple[str, ...]]:
    result = load_and_verify_us_governance_evidence(path)
    lines = [
        "=== QuantOS US Governance Evidence Verification ===",
        f"File: {result.evidence_path}",
        f"Status: {result.file_status}",
        f"Metadata Validated: {'YES' if result.metadata_validated else 'NO'}",
        f"Rules Validated: {'YES' if result.rules_validated else 'NO'}",
        "PAPER_GOVERNANCE_APPROVED: NO",
        "PAPER_ENABLED: NO",
        "LIVE_ENABLED: NO",
    ]
    for sym in result.symbols:
        lines.append(
            f"- {sym.symbol}/{sym.exchange}: metadata={sym.metadata_state.value}, "
            f"rules={sym.rule_source_state.value}"
        )
    if result.blockers:
        lines.append(f"--- Blockers ({len(result.blockers)}) ---")
        lines.extend(f"- {code}" for code in result.blockers)
    exit_code = 1 if result.file_status == "INVALID_OR_CONFLICT" else 0
    return exit_code, tuple(lines)


async def _fetch_us_watchlist(
    *,
    symbols: tuple[str, ...],
    start_date: str,
    timeframe: Literal["1Day", "1Min"],
    adjustment: Literal["raw", "split"],
    out_dir: Path,
) -> tuple[str, ...]:
    discovery, _ = provider_doctor(ProviderSelection.ALPACA)
    if not discovery.alpaca_configured:
        raise RuntimeError("ALPACA_CONFIGURATION_MISSING")
    credentials = AlpacaCredentials.from_environment()
    assert credentials is not None
    feed = _feed(os.environ["QUANTOS_ALPACA_FEED"])
    client = AlpacaMarketDataHttpClient(
        endpoint=os.environ["QUANTOS_ALPACA_MARKET_DATA_ENDPOINT"],
        feed=feed,
        credentials=credentials,
    )
    start_dt = datetime.fromisoformat(start_date).replace(tzinfo=timezone.utc)
    manifest = await download_us_watchlist_history(
        client=client,
        symbols=symbols,
        start=start_dt,
        timeframe=timeframe,
        adjustment=adjustment,
        output_dir=out_dir,
    )
    lines = [
        "=== QuantOS US Watchlist Historical Download (Read-Only) ===",
        f"Feed: {feed.value} | Timeframe: {timeframe} | "
        f"Adjustment: {adjustment} | Start: {start_date}",
        f"Network calls: {manifest['network_calls']} | Trading API calls: 0",
        f"Output dir: {out_dir}",
    ]
    rows = manifest.get("symbols", [])
    if isinstance(rows, list):
        for row in rows:
            if isinstance(row, dict):
                lines.append(
                    f"- {row.get('symbol')}: {row.get('status')} | "
                    f"bars={row.get('bar_count')} | "
                    f"{row.get('start_date')}..{row.get('end_date')}"
                )
    return tuple(lines)


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "provider" and args.provider_command == "doctor":
        selection = ProviderSelection(args.provider)
        discovery, lines = provider_doctor(selection)
        for line in lines:
            print(line)
        if args.smoke:
            evidence_path = (
                Path(args.write_evidence) if args.write_evidence is not None else None
            )
            try:
                smoke_lines = asyncio.run(
                    _smoke(selection, discovery, write_evidence=evidence_path)
                )
            except Exception:
                print("Provider smoke: FAILED")
                print("Trading API calls: 0")
                return 1
            for line in smoke_lines:
                print(line)
        return doctor_exit_code(discovery)
    if args.command == "preflight" and args.preflight_command == "status":
        packet_path = (
            Path(args.write_review_packet)
            if args.write_review_packet is not None
            else None
        )
        for line in _preflight_status_lines(
            args.market,
            alpaca_evidence_path=Path(args.alpaca_evidence),
            us_evidence_path=Path(args.us_evidence),
            write_review_packet=packet_path,
        ):
            print(line)
        return 0
    if args.command == "snapshot" and args.snapshot_command == "inspect":
        try:
            exit_code, lines = _snapshot_inspect(
                Path(args.root),
                args.snapshot_id,
            )
        except Exception as exc:
            print(f"Snapshot inspect failed: {type(exc).__name__}")
            return 1
        for line in lines:
            print(line)
        return exit_code
    if args.command == "shadow" and args.shadow_command == "run":
        out_path = Path(args.write_observables)
        if args.live_alpaca:
            try:
                shadow_lines = asyncio.run(
                    _run_us_shadow_live_alpaca(
                        out_path,
                        timeframe=args.timeframe,
                        fast_window=args.fast_window,
                        slow_window=args.slow_window,
                        limit=args.limit,
                    )
                )
            except Exception as exc:
                print(f"US live shadow run failed: {type(exc).__name__}")
                print("Order submitted: NO")
                print("Trading API calls: 0")
                return 1
            for line in shadow_lines:
                print(line)
            return 0
        for line in _run_us_shadow_drill(
            out_path,
            fast_window=args.fast_window,
            slow_window=args.slow_window,
        ):
            print(line)
        return 0
    if (
        args.command == "governance"
        and args.governance_command == "init-us-evidence-template"
    ):
        for line in _write_us_evidence_template(Path(args.out)):
            print(line)
        return 0
    if (
        args.command == "governance"
        and args.governance_command == "verify-us-evidence"
    ):
        exit_code, verify_lines = _verify_us_evidence_file(Path(args.file))
        for line in verify_lines:
            print(line)
        return exit_code
    if (
        args.command == "research"
        and args.research_command == "fetch-us-watchlist"
    ):
        symbols = tuple(
            item.strip().upper()
            for item in str(args.symbols).split(",")
            if item.strip()
        )
        try:
            fetch_lines = asyncio.run(
                _fetch_us_watchlist(
                    symbols=symbols,
                    start_date=args.start,
                    timeframe=args.timeframe,
                    adjustment=args.adjustment,
                    out_dir=Path(args.out_dir),
                )
            )
        except Exception as exc:
            print(f"US watchlist download failed: {type(exc).__name__}")
            print("Trading API calls: 0")
            return 1
        for line in fetch_lines:
            print(line)
        return 0
    if (
        args.command == "research"
        and args.research_command == "backtest-us-watchlist"
    ):
        symbols = tuple(
            item.strip().upper()
            for item in str(args.symbols).split(",")
            if item.strip()
        )
        initial_cash = Decimal(str(args.initial_cash))
        slippage_bps = Decimal(str(args.slippage_bps))
        commission_bps = Decimal(str(args.commission_bps))
        results = run_us_watchlist_backtest(
            symbols=symbols,
            data_dir=Path(args.data_dir),
            adjustment=args.adjustment,
            initial_cash=initial_cash,
            slippage_bps=slippage_bps,
            commission_bps=commission_bps,
        )
        report_md = render_watchlist_backtest_markdown(
            results,
            adjustment=args.adjustment,
            initial_cash=initial_cash,
            slippage_bps=slippage_bps,
            commission_bps=commission_bps,
        )
        if args.out is not None:
            out_path = Path(args.out)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(report_md, encoding="utf-8")
            print(f"Backtest report written: {out_path}")
        else:
            print(report_md)
        return 0
    if (
        args.command == "research"
        and args.research_command == "compare-tsla"
    ):
        initial_cash = Decimal(str(args.initial_cash))
        slippage_bps = Decimal(str(args.slippage_bps))
        commission_bps = Decimal(str(args.commission_bps))
        lab_results = run_tsla_strategy_comparison(
            data_dir=Path(args.data_dir),
            initial_cash=initial_cash,
            slippage_bps=slippage_bps,
            commission_bps=commission_bps,
        )
        lab_md = render_tsla_comparison_markdown(
            lab_results,
            initial_cash=initial_cash,
            slippage_bps=slippage_bps,
            commission_bps=commission_bps,
        )
        if args.out is not None:
            out_path = Path(args.out)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(lab_md, encoding="utf-8")
            print(f"TSLA comparison report written: {out_path}")
        else:
            print(lab_md)
        return 0
    return 2
