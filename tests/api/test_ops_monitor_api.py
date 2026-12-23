"""API tests for M6-09 read-only operational monitor & dashboard."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from apps.api.main import create_app


async def _always_ok(_: object) -> bool:
    return True


def test_ops_endpoints_are_read_only_safe_and_secret_redacted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret_key = "ALPACA_TOP_SECRET_VALUE_XYZ"
    monkeypatch.setenv("QUANTOS_ALPACA_API_KEY", secret_key)
    monkeypatch.setenv("QUANTOS_ALPACA_API_SECRET", secret_key)

    app = create_app(
        database_health_check=_always_ok,
        redis_health_check=_always_ok,
    )
    with TestClient(app) as client:
        overview_resp = client.get("/ops/overview")
        assert overview_resp.status_code == 200
        assert secret_key not in overview_resp.text
        overview = overview_resp.json()
        assert overview["safety_gates"] == {
            "paper_governance_approved": False,
            "paper_activation_authorized": False,
            "paper_enabled": False,
            "live_enabled": False,
        }

        providers_resp = client.get("/ops/providers")
        assert providers_resp.status_code == 200
        assert secret_key not in providers_resp.text
        providers = providers_resp.json()
        assert providers["offline_only"] is True
        assert providers["network_calls"] == 0
        assert providers["secret_values_retained"] is False
        assert providers["trading_capability_present"] is False
        assert providers["alpaca"]["fields"]["api_key"] == "PRESENT"

        preflight_resp = client.get("/ops/preflight")
        assert preflight_resp.status_code == 200
        preflight = preflight_resp.json()
        assert preflight["scope_mode"] == "US_ONLY_CN_RESERVED"
        assert preflight["paper_enabled"] is False
        assert preflight["live_enabled"] is False
        assert preflight["market_tracks"]["us"]["status"] == "ACTIVE_PREPARATION"
        assert preflight["market_tracks"]["cn"]["status"] == "RESERVED_DEFERRED"
        assert len(preflight["instruments"]) == 4
        symbols = {item["symbol"] for item in preflight["instruments"]}
        assert symbols == {"510300", "159915", "SPY", "QQQ"}

        ks_resp = client.get("/ops/kill-switch")
        assert ks_resp.status_code == 200
        ks = ks_resp.json()
        assert ks["actions_independent"] is True
        assert ks["read_only_view"] is True
        action_names = [a["action"] for a in ks["actions"]]
        assert action_names == [
            "STOP_NEW_ORDERS",
            "CANCEL_OPEN_ORDERS",
            "CLOSE_POSITIONS",
        ]

        obs_resp = client.get("/ops/us-observability")
        assert obs_resp.status_code == 200
        assert secret_key not in obs_resp.text
        obs = obs_resp.json()
        assert obs["read_only"] is True
        assert obs["paper_enabled"] is False
        assert obs["live_enabled"] is False
        assert obs["us_feed"]["trading_api_calls"] == 0

        dash_resp = client.get("/ops/dashboard")
        assert dash_resp.status_code == 200
        assert "text/html" in dash_resp.headers["content-type"]
        assert "PAPER_ENABLED: NO" in dash_resp.text
        assert "LIVE_ENABLED: NO" in dash_resp.text
        assert "Runtime Observables" in dash_resp.text
        assert secret_key not in dash_resp.text
