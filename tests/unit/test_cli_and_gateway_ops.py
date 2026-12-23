"""Unit tests for M6-08 CLI ops commands and QMT gateway diagnostics/resubscribe."""

from __future__ import annotations

import importlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType
from uuid import uuid4

import pytest

from quantos.cli import main as cli_main
from quantos.governance.us_paper_readiness import SanitizedAlpacaSmokeEvidence
from quantos.providers.alpaca.adapter import AlpacaFeedClass
from quantos.providers.smoke import ProviderSmokeOutcome, SmokeCheckState


def test_cli_preflight_status_is_offline_and_redacted(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    secret_marker = "SUPER_SECRET_ALPACA_TOKEN_999"
    monkeypatch.setenv("QUANTOS_ALPACA_API_KEY", secret_marker)
    monkeypatch.setenv("QUANTOS_ALPACA_API_SECRET", secret_marker)
    exit_code = cli_main(["preflight", "status"])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "PAPER_ENABLED: NO" in out
    assert "LIVE_ENABLED: NO" in out
    assert "510300/SSE, 159915/SZSE, SPY/ARCX, QQQ/XNAS" in out
    assert "HUMAN_GOVERNANCE_APPROVAL_ABSENT" in out
    assert secret_marker not in out


def test_cli_preflight_status_us_mode_reserves_cn(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("QUANTOS_QMT_GATEWAY_HOST", raising=False)
    exit_code = cli_main(["preflight", "status", "--market", "us"])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "SCOPE_MODE: US_ONLY_CN_RESERVED" in out
    assert "US_TRACK_INSTRUMENTS: SPY/ARCX, QQQ/XNAS" in out
    assert "CN_TRACK_STATUS: RESERVED_DEFERRED" in out
    assert "QMT_CONFIGURATION_OR_VALIDATION_PENDING" not in out
    assert "PAPER_ENABLED: NO" in out
    assert "LIVE_ENABLED: NO" in out


def test_cli_preflight_status_us_mode_with_evidence_and_review_packet(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    evidence_file = tmp_path / "alpaca_smoke.json"
    packet_file = tmp_path / "us_review_packet.json"
    evidence = SanitizedAlpacaSmokeEvidence(
        validated_at=datetime(2026, 12, 23, 6, 44, tzinfo=timezone.utc),
        feed_capability=AlpacaFeedClass.IEX_LIMITED,
        authentication=SmokeCheckState.PASS,
        freshness=SmokeCheckState.PASS,
        mapping=SmokeCheckState.PASS,
        outcome=ProviderSmokeOutcome.PASSED,
        symbols_checked=("SPY", "QQQ"),
        network_calls=2,
    )
    evidence_file.write_text(
        json.dumps(evidence.model_dump(mode="json"), sort_keys=True),
        encoding="utf-8",
    )
    exit_code = cli_main(
        [
            "preflight",
            "status",
            "--market",
            "us",
            "--alpaca-evidence",
            str(evidence_file),
            "--write-review-packet",
            str(packet_file),
        ]
    )
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "ALPACA_SMOKE_EVIDENCE: PASSED" in out
    assert "ALPACA_CONFIGURATION_OR_VALIDATION_PENDING" not in out
    assert packet_file.exists()
    packet = json.loads(packet_file.read_text(encoding="utf-8"))
    assert packet["scope_mode"] == "US_ONLY_CN_RESERVED"
    assert packet["alpaca_smoke_outcome"] == "PASSED"
    assert packet["paper_enabled"] is False
    assert packet["live_enabled"] is False


def test_cli_shadow_run_and_governance_us_template(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    obs_path = tmp_path / "us_shadow_observables.json"
    exit_code = cli_main(
        ["shadow", "run", "--market", "us", "--write-observables", str(obs_path)]
    )
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "Order submitted: NO" in out
    assert "Trading API calls: 0" in out
    assert obs_path.exists()
    obs_payload = json.loads(obs_path.read_text(encoding="utf-8"))
    assert obs_payload["read_only"] is True
    assert obs_payload["paper_enabled"] is False
    assert obs_payload["live_enabled"] is False
    assert len(obs_payload["snapshots"]) == 1

    tpl_path = tmp_path / "us_evidence_template.json"
    tpl_exit = cli_main(
        ["governance", "init-us-evidence-template", "--out", str(tpl_path)]
    )
    tpl_out = capsys.readouterr().out
    assert tpl_exit == 0
    assert "Validation state: PENDING" in tpl_out
    tpl_data = json.loads(tpl_path.read_text(encoding="utf-8"))
    assert tpl_data["scope_mode"] == "US_ONLY_CN_RESERVED"
    assert tpl_data["paper_enabled"] is False
    assert {item["symbol"] for item in tpl_data["instruments"]} == {"SPY", "QQQ"}

    verify_exit = cli_main(
        ["governance", "verify-us-evidence", "--file", str(tpl_path)]
    )
    verify_out = capsys.readouterr().out
    assert verify_exit == 0
    assert "Status: PENDING" in verify_out
    assert "PAPER_ENABLED: NO" in verify_out


def test_cli_snapshot_inspect_empty_root(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_code = cli_main(["snapshot", "inspect", "--root", str(tmp_path)])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "Snapshots found: 0" in out


def test_cli_snapshot_inspect_invalid_uuid_fails_closed(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_code = cli_main(
        [
            "snapshot",
            "inspect",
            "--root",
            str(tmp_path),
            "--snapshot-id",
            "not-a-uuid",
        ]
    )
    out = capsys.readouterr().out
    assert exit_code == 1
    assert "Snapshot inspect failed: ValueError" in out


def test_qmt_gateway_reconnect_and_diagnostics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tools_dir = str(Path(__file__).resolve().parents[2] / "tools" / "qmt_gateway")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)

    config_mod = importlib.import_module("qmt_gateway.config")
    runtime_mod = importlib.import_module("qmt_gateway.runtime")

    unsubscribed: list[int] = []
    connect_calls = 0
    next_id = 100

    class FakeXtData(ModuleType):
        def connect(self) -> None:
            nonlocal connect_calls
            connect_calls += 1

        def subscribe_quote(
            self,
            symbol: str,
            *,
            period: str,
            callback: object,
        ) -> int:
            nonlocal next_id
            next_id += 1
            return next_id

        def unsubscribe_quote(self, sub_id: int) -> None:
            unsubscribed.append(sub_id)

    fake_xtdata = FakeXtData("xtquant.xtdata")
    monkeypatch.setattr(
        runtime_mod.importlib,
        "import_module",
        lambda name: fake_xtdata if name == "xtquant.xtdata" else None,
    )

    cfg = config_mod.GatewayConfig(
        listen_host="127.0.0.1",
        listen_port=18888,
        gateway_id=uuid4(),
        target_identity="LOCAL_WINDOWS_QMT",
        heartbeat_interval_seconds=10,
        protocol_version="QMT_GATEWAY_PROTOCOL_V1",
        allowed_symbols=("510300.SH", "159915.SZ"),
        security_mode="LOCALHOST_ONLY",
        credential_reference=None,
        tls_certificate_path=None,
        tls_private_key_path=None,
    )
    rt = runtime_mod.XtDataRuntime(cfg)
    rt.start()
    diag_before = rt.diagnostics()
    assert diag_before["xtdata_loaded"] is True
    assert diag_before["provider_connected"] is True
    assert diag_before["reconnect_count"] == 0
    assert diag_before["missing_subscriptions"] == []
    assert diag_before["trading_functions_enabled"] is False
    assert diag_before["ready"] is False

    diag_after = rt.reconnect_and_resubscribe()
    assert connect_calls == 2
    assert len(unsubscribed) == 4
    assert diag_after["reconnect_count"] == 1
    assert diag_after["last_reconnect_at"] is not None
    assert diag_after["active_subscriptions"] == ["159915.SZ", "510300.SH"]
    assert diag_after["trading_functions_enabled"] is False
