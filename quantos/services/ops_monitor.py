"""Read-only operational monitoring aggregation and dashboard renderer.

Inspired by VeighNa Studio's single-pane operational visibility while strictly
enforcing QuantOS safety invariants:
- Offline-only configuration discovery (zero network calls)
- Zero secret retention or leakage
- Explicit separation of STOP_NEW_ORDERS, CANCEL_OPEN_ORDERS, CLOSE_POSITIONS
- PAPER_ENABLED and LIVE_ENABLED remain disabled until separately governed
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from quantos.governance.us_paper_readiness import (
    DEFAULT_US_GOVERNANCE_EVIDENCE_PATH,
    load_and_verify_us_governance_evidence,
)
from quantos.providers.configuration import (
    DualMarketEnvironmentDiscovery,
    discover_dual_market_environment,
)
from quantos.services.us_market_observability import (
    DEFAULT_ALPACA_SMOKE_EVIDENCE_PATH,
    UsMarketObservabilityRegistry,
    inspect_alpaca_smoke_evidence_file,
)

_FORMAL_CANDIDATES: tuple[dict[str, str], ...] = (
    {
        "symbol": "510300",
        "exchange": "SSE",
        "market": "CN",
        "provider": "QMT_GATEWAY",
        "order_types": "LIMIT",
        "tif": "DAY",
    },
    {
        "symbol": "159915",
        "exchange": "SZSE",
        "market": "CN",
        "provider": "QMT_GATEWAY",
        "order_types": "LIMIT",
        "tif": "DAY",
    },
    {
        "symbol": "SPY",
        "exchange": "ARCX",
        "market": "US",
        "provider": "ALPACA_MARKET_DATA",
        "order_types": "MARKET,LIMIT",
        "tif": "DAY",
    },
    {
        "symbol": "QQQ",
        "exchange": "XNAS",
        "market": "US",
        "provider": "ALPACA_MARKET_DATA",
        "order_types": "MARKET,LIMIT",
        "tif": "DAY",
    },
)


class OpsMonitorService:
    """Strictly read-only, secret-safe operational status aggregator."""

    def __init__(
        self,
        *,
        alpaca_evidence_path: Path | None = None,
        us_governance_evidence_path: Path | None = None,
        observability_registry: UsMarketObservabilityRegistry | None = None,
    ) -> None:
        self._alpaca_evidence_path = (
            DEFAULT_ALPACA_SMOKE_EVIDENCE_PATH
            if alpaca_evidence_path is None
            else alpaca_evidence_path
        )
        self._us_governance_evidence_path = (
            DEFAULT_US_GOVERNANCE_EVIDENCE_PATH
            if us_governance_evidence_path is None
            else us_governance_evidence_path
        )
        self._observability_registry = (
            observability_registry
            if observability_registry is not None
            else UsMarketObservabilityRegistry(
                alpaca_evidence_path=self._alpaca_evidence_path
            )
        )

    @property
    def observability_registry(self) -> UsMarketObservabilityRegistry:
        return self._observability_registry

    def _discover(
        self, environ: Mapping[str, str] | None = None
    ) -> DualMarketEnvironmentDiscovery:
        return discover_dual_market_environment(
            os.environ if environ is None else environ
        )

    def providers_snapshot(
        self, environ: Mapping[str, str] | None = None
    ) -> dict[str, Any]:
        discovery = self._discover(environ)
        return {
            "checked_at": datetime.now(timezone.utc).isoformat(),
            "offline_only": True,
            "network_calls": 0,
            "secret_values_retained": False,
            "trading_capability_present": False,
            "qmt": {
                "market": "CN",
                "configured": discovery.qmt_configured,
                "windows_gateway_only": True,
                "fields": {
                    "host": discovery.qmt_gateway_host.value,
                    "port": discovery.qmt_gateway_port.value,
                    "identity": discovery.qmt_gateway_identity.value,
                    "transport_security": discovery.qmt_transport_security.value,
                    "credential_reference": discovery.qmt_credential_reference.value,
                    "expected_provider_family": (
                        discovery.qmt_expected_provider_family.value
                    ),
                },
            },
            "alpaca": {
                "market": "US",
                "configured": discovery.alpaca_configured,
                "market_data_only": True,
                "fields": {
                    "api_key": discovery.alpaca_api_key.value,
                    "api_secret": discovery.alpaca_api_secret.value,
                    "feed": discovery.alpaca_feed_selection.value,
                    "endpoint": discovery.alpaca_market_data_endpoint.value,
                },
            },
        }

    def preflight_snapshot(
        self, environ: Mapping[str, str] | None = None
    ) -> dict[str, Any]:
        discovery = self._discover(environ)
        feed_state, _ = inspect_alpaca_smoke_evidence_file(self._alpaca_evidence_path)
        us_gov = load_and_verify_us_governance_evidence(
            self._us_governance_evidence_path
        )
        us_gov_by_symbol: dict[str, Any] = {
            str(item.symbol): item for item in us_gov.symbols
        }
        alpaca_smoke_passed = (
            feed_state.evidence_status == "VALIDATED"
            and feed_state.outcome == "PASSED"
        )

        us_blockers: list[str] = []
        if feed_state.evidence_status == "TAMPERED_OR_INVALID":
            us_blockers.append("ALPACA_SMOKE_EVIDENCE_TAMPERED_OR_INVALID")
        elif not alpaca_smoke_passed:
            if not discovery.alpaca_configured:
                us_blockers.append("ALPACA_CONFIGURATION_OR_VALIDATION_PENDING")
            else:
                us_blockers.append("ALPACA_READ_ONLY_SMOKE_EVIDENCE_MISSING")
        us_blockers.extend(us_gov.blockers)
        us_blockers.extend(
            (
                "HUMAN_GOVERNANCE_APPROVAL_ABSENT",
                "PAPER_ACTIVATION_AUTHORITY_ABSENT",
                "PAPER_ENVIRONMENT_DISABLED",
            )
        )
        us_blockers = list(dict.fromkeys(us_blockers))
        blockers: list[str] = []
        if not discovery.qmt_configured:
            blockers.append("QMT_CONFIGURATION_OR_VALIDATION_PENDING")
        if not alpaca_smoke_passed and not discovery.alpaca_configured:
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
        us_engineering_ready = (
            alpaca_smoke_passed
            and us_gov.metadata_validated
            and us_gov.rules_validated
        )
        us_track_status = (
            "BLOCKED"
            if (
                feed_state.evidence_status == "TAMPERED_OR_INVALID"
                or us_gov.file_status == "INVALID_OR_CONFLICT"
            )
            else (
                "READY_FOR_HUMAN_REVIEW"
                if us_engineering_ready
                else "ACTIVE_PREPARATION"
            )
        )
        instruments = []
        for item in _FORMAL_CANDIDATES:
            is_cn = item["market"] == "CN"
            provider_ok = (
                discovery.qmt_configured if is_cn else discovery.alpaca_configured
            )
            market_data_state = (
                "RESERVED_DEFERRED"
                if is_cn
                else (
                    "VALIDATED"
                    if alpaca_smoke_passed
                    else (
                        "BLOCKED"
                        if feed_state.evidence_status == "TAMPERED_OR_INVALID"
                        else "PENDING"
                    )
                )
            )
            gov_sym = None if is_cn else us_gov_by_symbol.get(item["symbol"])
            meta_state = (
                "PENDING" if gov_sym is None else gov_sym.metadata_state.value
            )
            rule_state = (
                "PENDING" if gov_sym is None else gov_sym.rule_source_state.value
            )
            instruments.append(
                {
                    **item,
                    "track_status": (
                        "RESERVED_DEFERRED" if is_cn else us_track_status
                    ),
                    "provider_config": "CONFIGURED" if provider_ok else "PENDING",
                    "market_data_state": market_data_state,
                    "metadata_state": meta_state,
                    "mapping_state": (
                        "VALIDATED"
                        if (not is_cn and alpaca_smoke_passed)
                        else "VALIDATION_PENDING"
                    ),
                    "rule_source_state": rule_state,
                    "readiness": (
                        "RESERVED_DEFERRED"
                        if is_cn
                        else (
                            "READY_FOR_HUMAN_REVIEW"
                            if (
                                market_data_state == "VALIDATED"
                                and meta_state == "VALIDATED"
                                and rule_state == "VALIDATED"
                            )
                            else "PENDING"
                        )
                    ),
                }
            )
        return {
            "checked_at": datetime.now(timezone.utc).isoformat(),
            "scope_mode": "US_ONLY_CN_RESERVED",
            "formal_scope_configured": True,
            "paper_governance_approved": False,
            "paper_activation_authorized": False,
            "paper_enabled": False,
            "live_enabled": False,
            "market_tracks": {
                "us": {
                    "status": us_track_status,
                    "provider": "ALPACA_MARKET_DATA",
                    "symbols": ["SPY", "QQQ"],
                    "alpaca_smoke": feed_state.model_dump(mode="json"),
                    "governance_evidence": {
                        "file_status": us_gov.file_status,
                        "metadata_validated": us_gov.metadata_validated,
                        "rules_validated": us_gov.rules_validated,
                    },
                    "blocker_count": len(us_blockers),
                    "blockers": us_blockers,
                },
                "cn": {
                    "status": "RESERVED_DEFERRED",
                    "provider": "QMT_GATEWAY",
                    "symbols": ["510300", "159915"],
                    "reason": "CN_INTERFACE_RESERVED_WINDOWS_QMT_UNAVAILABLE",
                },
            },
            "blocker_count": len(blockers),
            "blockers": blockers,
            "instruments": instruments,
        }

    def us_observability_snapshot(self) -> dict[str, Any]:
        return self._observability_registry.snapshot()

    def kill_switch_snapshot(self) -> dict[str, Any]:
        return {
            "checked_at": datetime.now(timezone.utc).isoformat(),
            "actions_independent": True,
            "read_only_view": True,
            "actions": [
                {
                    "action": "STOP_NEW_ORDERS",
                    "active": True,
                    "scope": "Revokes unconsumed RiskAuthorization only; "
                    "does not cancel open orders or close positions.",
                },
                {
                    "action": "CANCEL_OPEN_ORDERS",
                    "active": False,
                    "scope": "Cancels open executable orders via formal "
                    "CancellationService; distinct from authorization revocation.",
                },
                {
                    "action": "CLOSE_POSITIONS",
                    "active": False,
                    "scope": "Automated position liquidation remains explicitly "
                    "disabled and separately governed.",
                },
            ],
        }

    def overview(
        self,
        *,
        app_name: str,
        app_version: str,
        environment: str,
        environ: Mapping[str, str] | None = None,
    ) -> dict[str, Any]:
        providers = self.providers_snapshot(environ)
        preflight = self.preflight_snapshot(environ)
        kill_switch = self.kill_switch_snapshot()
        return {
            "service": app_name,
            "version": app_version,
            "environment": environment,
            "checked_at": datetime.now(timezone.utc).isoformat(),
            "safety_gates": {
                "paper_governance_approved": False,
                "paper_activation_authorized": False,
                "paper_enabled": False,
                "live_enabled": False,
            },
            "providers": providers,
            "preflight": preflight,
            "us_observability": self.us_observability_snapshot(),
            "kill_switch": kill_switch,
        }


def render_ops_dashboard_html() -> str:
    """Render a self-contained, read-only dark operational dashboard."""
    return """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>QuantOS 运维监控台（只读）</title>
  <style>
    :root {
      --bg: #0f172a; --panel: #1e293b; --border: #334155;
      --text: #e2e8f0; --muted: #94a3b8;
      --ok: #22c55e; --warn: #f59e0b; --danger: #ef4444; --accent: #38bdf8;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0; padding: 20px; background: var(--bg); color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }
    header {
      display: flex; justify-content: space-between; align-items: center;
      padding: 14px 18px; background: var(--panel); border: 1px solid var(--border);
      border-radius: 10px; margin-bottom: 16px;
    }
    .badges { display: flex; gap: 8px; flex-wrap: wrap; }
    .badge {
      padding: 4px 10px; border-radius: 999px; font-size: 12px; font-weight: 600;
      border: 1px solid var(--border);
    }
    .badge.danger { background: rgba(239,68,68,.15); color: #fca5a5; }
    .badge.accent { background: rgba(56,189,248,.15); color: #7dd3fc; }
    .grid {
      display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
      gap: 16px; margin-bottom: 16px;
    }
    .card {
      background: var(--panel); border: 1px solid var(--border);
      border-radius: 10px; padding: 16px;
    }
    h1 { margin: 0; font-size: 18px; }
    h2 { margin: 0 0 12px 0; font-size: 15px; color: var(--accent); }
    table { width: 100%; border-collapse: collapse; font-size: 13px; }
    th, td {
      text-align: left; padding: 8px; border-bottom: 1px solid var(--border);
    }
    th { color: var(--muted); font-weight: 600; }
    .pill {
      display: inline-block; padding: 2px 8px; border-radius: 6px;
      font-size: 11px; font-weight: 600;
    }
    .pill.pending { background: rgba(245,158,11,.18); color: #fcd34d; }
    .pill.ok { background: rgba(34,197,94,.18); color: #86efac; }
    .pill.danger { background: rgba(239,68,68,.18); color: #fca5a5; }
    button {
      background: #0284c7; color: #fff; border: none; border-radius: 6px;
      padding: 6px 12px; cursor: pointer; font-size: 13px;
    }
    ul { margin: 0; padding-left: 18px; font-size: 13px; line-height: 1.7; }
    .muted { color: var(--muted); font-size: 12px; }
  </style>
</head>
<body>
  <header>
    <div>
      <h1>QuantOS 模拟盘运维监控台（只读离线模式）</h1>
      <div class="muted" id="meta">正在加载运行状态...</div>
    </div>
    <div class="badges">
      <span class="badge danger">PAPER_ENABLED: NO</span>
      <span class="badge danger">LIVE_ENABLED: NO</span>
      <span class="badge accent">READ-ONLY OPS</span>
      <button onclick="refresh()">刷新状态</button>
    </div>
  </header>

  <div class="grid">
    <section class="card">
      <h2>US 行情源与实测证据（主推进：Alpaca）</h2>
      <div id="us-evidence-panel" style="margin-bottom:10px;" class="muted">
        加载中...
      </div>
      <div id="alpaca-panel" class="muted">加载中...</div>
    </section>
    <section class="card">
      <h2>CN 行情网关（接口预留：QMT / XtData）</h2>
      <div class="muted" style="margin-bottom:8px;">
        状态：RESERVED_DEFERRED（等待 Windows QMT 环境，不阻塞美股）
      </div>
      <div id="qmt-panel" class="muted">加载中...</div>
    </section>
    <section class="card">
      <h2>Kill Switch 独立安全状态</h2>
      <div id="ks-panel" class="muted">加载中...</div>
    </section>
  </div>

  <section class="card" style="margin-bottom: 16px;">
    <h2>双市场正式候选标的 Preflight 门禁（美股主推进 / A股预留）</h2>
    <table>
      <thead>
        <tr>
          <th>标的</th><th>交易所</th><th>市场</th><th>通道状态</th><th>行情源</th>
          <th>委托类型</th><th>配置</th><th>行情实测</th><th>元数据</th><th>映射</th><th>规则</th>
        </tr>
      </thead>
      <tbody id="inst-body"></tbody>
    </table>
  </section>

  <section class="card" style="margin-bottom: 16px;">
    <h2>策略运行期观测变量（Read-Only Runtime Observables）</h2>
    <div id="strategy-obs-panel" class="muted">暂无运行中的策略观测快照。</div>
  </section>

  <section class="card">
    <h2>美股（US）当前阻塞项（Fail-Closed）</h2>
    <ul id="blockers"></ul>
  </section>

  <script>
    function renderFields(obj) {
      return Object.entries(obj).map(([k, v]) => {
        const cls = v === 'PRESENT' ? 'ok' : (v === 'ABSENT' ? 'pending' : 'danger');
        return `<div style="display:flex;justify-content:space-between;padding:4px 0;">
          <span>${k}</span><span class="pill ${cls}">${v}</span></div>`;
      }).join('');
    }
    async function refresh() {
      const res = await fetch('/ops/overview');
      const data = await res.json();
      const metaEl = document.getElementById('meta');
      metaEl.textContent =
        `${data.service} v${data.version} | ${data.environment} | ${data.checked_at}`;
      document.getElementById('qmt-panel').innerHTML =
        renderFields(data.providers.qmt.fields);
      const usEv = data.us_observability.us_feed;
      const evCls = usEv.outcome === 'PASSED' ? 'ok' :
        (usEv.evidence_status === 'TAMPERED_OR_INVALID' ? 'danger' : 'pending');
      const shortHash = usEv.evidence_hash ? usEv.evidence_hash.slice(0, 16) : '-';
      const evText = usEv.outcome || usEv.evidence_status;
      const feedText = usEv.feed_capability || '-';
      document.getElementById('us-evidence-panel').innerHTML =
        `<div><span class="pill ${evCls}">SMOKE: ${evText}</span> ` +
        `<span class="muted">Feed: ${feedText} | Hash: ${shortHash}</span></div>`;
      document.getElementById('alpaca-panel').innerHTML =
        renderFields(data.providers.alpaca.fields);
      document.getElementById('ks-panel').innerHTML =
        data.kill_switch.actions.map(a => {
          const cls = a.active ? 'danger' : 'ok';
          const state = a.active ? 'ACTIVE' : 'INACTIVE';
          return `<div style="margin-bottom:8px;">
            <span class="pill ${cls}">${a.action}: ${state}</span>
            <div class="muted" style="margin-top:2px;">${a.scope}</div>
          </div>`;
        }).join('');
      document.getElementById('inst-body').innerHTML =
        data.preflight.instruments.map(i => {
          const cfgCls = i.provider_config === 'CONFIGURED' ? 'ok' : 'pending';
          const trackCls =
            (i.track_status === 'RESERVED_DEFERRED' ||
             i.track_status === 'READY_FOR_HUMAN_REVIEW')
              ? 'ok'
              : (i.track_status === 'BLOCKED' ? 'danger' : 'pending');
          const mdCls = i.market_data_state === 'VALIDATED' ? 'ok' :
            (i.market_data_state === 'BLOCKED' ? 'danger' : 'pending');
          const metaCls = i.metadata_state === 'VALIDATED' ? 'ok' :
            ((i.metadata_state === 'BLOCKED' || i.metadata_state === 'CONFLICT')
              ? 'danger' : 'pending');
          const mapCls = i.mapping_state === 'VALIDATED' ? 'ok' : 'pending';
          const ruleCls = i.rule_source_state === 'VALIDATED' ? 'ok' :
            ((i.rule_source_state === 'BLOCKED' || i.rule_source_state === 'CONFLICT')
              ? 'danger' : 'pending');
          return `<tr>
            <td><strong>${i.symbol}</strong></td>
            <td>${i.exchange}</td><td>${i.market}</td>
            <td><span class="pill ${trackCls}">${i.track_status}</span></td>
            <td>${i.provider}</td><td>${i.order_types}</td>
            <td><span class="pill ${cfgCls}">${i.provider_config}</span></td>
            <td><span class="pill ${mdCls}">${i.market_data_state}</span></td>
            <td><span class="pill ${metaCls}">${i.metadata_state}</span></td>
            <td><span class="pill ${mapCls}">${i.mapping_state}</span></td>
            <td><span class="pill ${ruleCls}">${i.rule_source_state}</span></td>
          </tr>`;
        }).join('');
      const strategies = data.us_observability.strategies || [];
      document.getElementById('strategy-obs-panel').innerHTML = strategies.length === 0
        ? '<div class="muted">暂无运行中的策略观测快照（PAPER_ENABLED = NO）。</div>'
        : strategies.map(s => {
            const o = s.observables || {};
            const src = o.data_source || 'READ_ONLY';
            const tf = o.timeframe || '-';
            const rows = ['spy', 'qqq'].map(sym => {
              const dir = o[`${sym}_direction`] || 'NO_DATA';
              const dirCls = dir === 'LONG_TARGET' ? 'ok' : 'pending';
              return `<tr>
                <td><strong>${sym.toUpperCase()}</strong></td>
                <td>${o[`${sym}_bars`] ?? 0}</td>
                <td>${o[`${sym}_close`] ?? '-'}</td>
                <td>${o[`${sym}_fast_sma`] ?? '-'}</td>
                <td>${o[`${sym}_slow_sma`] ?? '-'}</td>
                <td><span class="pill ${dirCls}">${dir}</span></td>
              </tr>`;
            }).join('');
            return `<div style="margin-bottom:10px;">
              <div style="margin-bottom:8px;">
                <strong>${s.strategy_name}</strong> v${s.strategy_version}
                <span class="pill ok">${s.state}</span>
                <span class="pill pending">${src} (${tf})</span>
                <span class="muted">
                  最后 Bar: ${s.last_bar_time || '-'} | 下单: NO
                </span>
              </div>
              <table>
                <thead>
                  <tr>
                    <th>标的</th><th>已观测 Bar</th><th>最新收盘</th>
                    <th>Fast SMA (${o.fast_window ?? '-'})</th>
                    <th>Slow SMA (${o.slow_window ?? '-'})</th><th>影子方向</th>
                  </tr>
                </thead>
                <tbody>${rows}</tbody>
              </table>
            </div>`;
          }).join('');
      const usBlockers = data.preflight.market_tracks.us.blockers;
      document.getElementById('blockers').innerHTML =
        usBlockers.map(b => `<li><code>${b}</code></li>`).join('');
    }
    refresh();
  </script>
</body>
</html>
"""
