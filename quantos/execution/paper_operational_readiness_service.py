"""M5-06 aggregation, governance gates, operator routing, and runbooks."""

from __future__ import annotations

from collections.abc import Callable

from quantos.core.models.base import DomainModel
from quantos.execution.paper_operations import (
    NAMESPACES,
    PaperActivationDryRunResult,
    PaperActivationGateDecision,
    PaperActivationGateResult,
    PaperAuthorityBundle,
    PaperChecklistItem,
    PaperChecklistStatus,
    PaperComponentStatus,
    PaperGovernanceApprovalStatus,
    PaperGovernanceState,
    PaperOperationalReadinessEvaluation,
    PaperOperationalReadinessStatus,
    PaperOperatorAuditRecord,
    PaperOperatorCommand,
    PaperOperatorControl,
    PaperOperatorResult,
    PaperReadinessItem,
    PaperShutdownReadinessResult,
    PaperStartupReadinessResult,
    finish_operational_model,
)
from quantos.risk.enums import KillSwitch


class PaperOperationalInputs(DomainModel):
    database_available: bool
    migrations_current: bool
    risk_ready: bool
    authorization_ledger_ready: bool
    execution_ready: bool
    execution_recovery_ready: bool
    venue_ready: bool
    venue_recovery_ready: bool
    market_session_ready: bool
    runtime_ready: bool
    runtime_recovery_ready: bool
    market_authority_valid: bool
    model_authority_valid: bool
    reconciliation_clean: bool
    kill_switch_state_known: bool
    cache_available: bool
    adapter_available: bool
    account_identity_valid: bool
    authority_matches_governance: bool
    active_kill_switches: tuple[KillSwitch, ...] = ()


class PaperOperationalReadinessService:
    """Aggregate formal readiness facts without recalculating their logic."""

    def evaluate(
        self,
        *,
        inputs: PaperOperationalInputs,
        authorities: PaperAuthorityBundle,
        governance: PaperGovernanceState,
    ) -> PaperOperationalReadinessEvaluation:
        rows = self._rows(inputs, governance, authorities)
        blockers = tuple(
            row.reason
            for row in rows
            if row.required
            and row.status
            in {PaperComponentStatus.BLOCKED, PaperComponentStatus.NOT_AUTHORIZED}
        )
        warnings = tuple(
            row.reason for row in rows if row.status is PaperComponentStatus.DEGRADED
        )
        recovery_required = not (
            inputs.execution_recovery_ready
            and inputs.venue_recovery_ready
            and inputs.runtime_recovery_ready
        )
        reconciliation_required = not inputs.reconciliation_clean
        technical_block = any(
            row.status is PaperComponentStatus.BLOCKED
            for row in rows
            if row.component
            not in {
                "Execution Recovery",
                "Venue Recovery",
                "Runtime Recovery",
                "Reconciliation",
                "Governance",
            }
        )
        governance_mismatch = any(
            row.component == "Governance" and row.status is PaperComponentStatus.BLOCKED
            for row in rows
        )
        if technical_block or governance_mismatch:
            status = PaperOperationalReadinessStatus.BLOCKED
        elif reconciliation_required:
            status = PaperOperationalReadinessStatus.RECONCILIATION_REQUIRED
        elif recovery_required:
            status = PaperOperationalReadinessStatus.RECOVERY_REQUIRED
        elif any(row.status is PaperComponentStatus.DEGRADED for row in rows):
            status = PaperOperationalReadinessStatus.DEGRADED
        elif governance.approval_status is not PaperGovernanceApprovalStatus.APPROVED:
            status = PaperOperationalReadinessStatus.NOT_AUTHORIZED
        else:
            status = PaperOperationalReadinessStatus.READY_FOR_PAPER_ACTIVATION_REVIEW
        return finish_operational_model(
            PaperOperationalReadinessEvaluation,
            {
                "components": rows,
                "authorities": authorities,
                "governance_hash": governance.governance_hash,
                "governance_status": governance.approval_status,
                "recovery_required": recovery_required,
                "reconciliation_required": reconciliation_required,
                "active_kill_switches": inputs.active_kill_switches,
                "status": status,
                "blockers": blockers,
                "warnings": warnings,
                "paper_activation_authorized": False,
                "paper_enabled": False,
                "live_enabled": False,
            },
            id_field="evaluation_id",
            hash_field="evaluation_hash",
            namespace=NAMESPACES[2],
        )

    def _rows(
        self,
        inputs: PaperOperationalInputs,
        governance: PaperGovernanceState,
        authorities: PaperAuthorityBundle,
    ) -> tuple[PaperReadinessItem, ...]:
        def binary(name: str, ready: bool, failure: str) -> PaperReadinessItem:
            return PaperReadinessItem(
                component=name,
                status=(
                    PaperComponentStatus.READY
                    if ready
                    else PaperComponentStatus.BLOCKED
                ),
                reason="ready" if ready else failure,
            )

        cache = PaperReadinessItem(
            component="Cache",
            status=(
                PaperComponentStatus.READY
                if inputs.cache_available
                else PaperComponentStatus.DEGRADED
            ),
            required=False,
            reason=(
                "ready"
                if inputs.cache_available
                else "cache degraded; durable database remains authority"
            ),
        )
        known_switch = inputs.kill_switch_state_known
        stop_orders = KillSwitch.STOP_NEW_ORDERS in inputs.active_kill_switches
        kill_switch = PaperReadinessItem(
            component="Kill Switch",
            status=(
                PaperComponentStatus.READY
                if known_switch and not stop_orders
                else PaperComponentStatus.BLOCKED
            ),
            reason=(
                "known and STOP_NEW_ORDERS inactive"
                if known_switch and not stop_orders
                else (
                    "STOP_NEW_ORDERS active"
                    if known_switch
                    else "kill-switch state unknown"
                )
            ),
        )
        authority_match = (
            inputs.authority_matches_governance
            and governance.authorities == authorities
        )
        governance_status = (
            PaperComponentStatus.READY
            if governance.approval_status is PaperGovernanceApprovalStatus.APPROVED
            and authority_match
            else (
                PaperComponentStatus.BLOCKED
                if governance.approval_status is PaperGovernanceApprovalStatus.APPROVED
                else PaperComponentStatus.NOT_AUTHORIZED
            )
        )
        governance_row = PaperReadinessItem(
            component="Governance",
            status=governance_status,
            reason=(
                "approved shape and exact authorities match"
                if governance_status is PaperComponentStatus.READY
                else (
                    "governance authority mismatch"
                    if governance_status is PaperComponentStatus.BLOCKED
                    else f"governance is {governance.approval_status.value}"
                )
            ),
        )
        return (
            binary("Database", inputs.database_available, "database unavailable"),
            binary("Migrations", inputs.migrations_current, "schema mismatch"),
            binary("Risk", inputs.risk_ready, "Risk readiness blocked"),
            binary(
                "Authorization Ledger",
                inputs.authorization_ledger_ready,
                "authorization ledger unavailable",
            ),
            binary("Execution", inputs.execution_ready, "execution not ready"),
            binary(
                "Execution Recovery",
                inputs.execution_recovery_ready,
                "execution recovery required",
            ),
            binary("Venue", inputs.venue_ready, "venue not ready"),
            binary(
                "Venue Recovery",
                inputs.venue_recovery_ready,
                "venue recovery required",
            ),
            binary(
                "Market Session",
                inputs.market_session_ready,
                "market session invalid",
            ),
            binary("Runtime", inputs.runtime_ready, "runtime not ready"),
            binary(
                "Runtime Recovery",
                inputs.runtime_recovery_ready,
                "runtime recovery required",
            ),
            binary(
                "Market Authority",
                inputs.market_authority_valid,
                "market authority mismatch",
            ),
            binary(
                "Model Authority",
                inputs.model_authority_valid,
                "model-set mismatch",
            ),
            binary(
                "Reconciliation",
                inputs.reconciliation_clean,
                "reconciliation required",
            ),
            kill_switch,
            binary("Paper Adapter", inputs.adapter_available, "adapter unavailable"),
            binary(
                "Paper Account",
                inputs.account_identity_valid,
                "account identity invalid",
            ),
            cache,
            governance_row,
        )


class PaperActivationGate:
    def evaluate(
        self,
        *,
        readiness: PaperOperationalReadinessEvaluation,
        governance: PaperGovernanceState,
        requested_authorities: PaperAuthorityBundle,
        actual_activation_requested: bool,
    ) -> PaperActivationGateResult:
        blockers = list(readiness.blockers)
        exact = (
            governance.authorities == requested_authorities
            and readiness.authorities == requested_authorities
        )
        technically_ready = readiness.status is (
            PaperOperationalReadinessStatus.READY_FOR_PAPER_ACTIVATION_REVIEW
        )
        approved = governance.approval_status is PaperGovernanceApprovalStatus.APPROVED
        if not exact:
            blockers.append("governance authority mismatch")
        if not approved:
            blockers.append("explicit human governance approval absent")
        if not technically_ready:
            blockers.append("operational readiness is not activation-review ready")
        if actual_activation_requested:
            blockers.append("M5-06 prohibits actual PAPER activation")
        decision = (
            PaperActivationGateDecision.REVIEW_REQUIRED
            if technically_ready
            and approved
            and exact
            and not actual_activation_requested
            else PaperActivationGateDecision.DENIED
        )
        return finish_operational_model(
            PaperActivationGateResult,
            {
                "readiness_hash": readiness.evaluation_hash,
                "governance_hash": governance.governance_hash,
                "requested_authority_hash": requested_authorities.authority_hash,
                "decision": decision,
                "blockers": tuple(dict.fromkeys(blockers)),
                "actual_activation_performed": False,
            },
            id_field="gate_result_id",
            hash_field="result_hash",
            namespace=NAMESPACES[3],
        )


class PaperActivationDryRun:
    def evaluate(
        self,
        *,
        readiness: PaperOperationalReadinessEvaluation,
        governance: PaperGovernanceState,
        requested_authorities: PaperAuthorityBundle,
    ) -> PaperActivationDryRunResult:
        gate = PaperActivationGate().evaluate(
            readiness=readiness,
            governance=governance,
            requested_authorities=requested_authorities,
            actual_activation_requested=False,
        )
        would_allow = gate.decision is PaperActivationGateDecision.REVIEW_REQUIRED
        return finish_operational_model(
            PaperActivationDryRunResult,
            {
                "readiness_hash": readiness.evaluation_hash,
                "governance_hash": governance.governance_hash,
                "authority_hash": requested_authorities.authority_hash,
                "blockers": gate.blockers,
                "warnings": readiness.warnings,
                "would_allow_activation": would_allow,
                "actual_activation_performed": False,
                "paper_enabled": False,
                "live_enabled": False,
            },
            id_field="dry_run_id",
            hash_field="result_hash",
            namespace=NAMESPACES[1],
        )


class PaperStartupChecklist:
    def evaluate(
        self,
        *,
        inputs: PaperOperationalInputs,
        readiness: PaperOperationalReadinessEvaluation,
        gate: PaperActivationGateResult,
    ) -> PaperStartupReadinessResult:
        checks = (
            self._check(1, "runtime configuration authority", True),
            self._check(2, "database availability", inputs.database_available),
            self._check(3, "migrations current", inputs.migrations_current),
            self._check(
                4,
                "M3/M4 readiness",
                inputs.risk_ready and inputs.execution_ready,
            ),
            self._check(5, "Paper venue integrity", inputs.venue_ready),
            self._check(6, "Paper runtime integrity", inputs.runtime_ready),
            self._check(
                7,
                "recovery scan",
                inputs.execution_recovery_ready
                and inputs.venue_recovery_ready
                and inputs.runtime_recovery_ready,
            ),
            self._check(8, "reconciliation scan", inputs.reconciliation_clean),
            self._check(9, "model authority", inputs.model_authority_valid),
            self._check(10, "market authority", inputs.market_authority_valid),
            self._check(
                11,
                "governance",
                readiness.governance_status is PaperGovernanceApprovalStatus.APPROVED,
            ),
            self._check(12, "kill-switch state", inputs.kill_switch_state_known),
            self._check(
                13,
                "final activation gate",
                gate.decision is PaperActivationGateDecision.REVIEW_REQUIRED,
            ),
        )
        blockers = tuple(
            item.reason
            for item in checks
            if item.status is PaperChecklistStatus.BLOCKED
        )
        warnings = readiness.warnings
        return finish_operational_model(
            PaperStartupReadinessResult,
            {
                "checks": checks,
                "blockers": blockers,
                "warnings": warnings,
                "authorization_state": readiness.governance_status,
                "activation_allowed": False,
            },
            id_field="result_id",
            hash_field="result_hash",
            namespace=NAMESPACES[9],
        )

    @staticmethod
    def _check(sequence: int, name: str, passed: bool) -> PaperChecklistItem:
        return PaperChecklistItem(
            sequence=sequence,
            check=name,
            status=(
                PaperChecklistStatus.PASS if passed else PaperChecklistStatus.BLOCKED
            ),
            reason="pass" if passed else f"{name} blocked",
        )


class PaperShutdownChecklist:
    def evaluate(
        self,
        *,
        intake_stopped: bool,
        processing_events_classified: bool,
        checkpoint_persisted: bool,
        open_orders_inspected: bool,
        ambiguous_operations_inspected: bool,
        recovery_inspected: bool,
        market_session_decision_recorded: bool,
        final_integrity_valid: bool,
        runtime_stopped: bool,
        open_orders_remain: bool,
    ) -> PaperShutdownReadinessResult:
        facts = (
            ("stop new runtime intake", intake_stopped),
            ("classify PROCESSING events", processing_events_classified),
            ("persist checkpoint", checkpoint_persisted),
            ("inspect open orders", open_orders_inspected),
            ("inspect ambiguous operations", ambiguous_operations_inspected),
            ("inspect reconciliation and recovery", recovery_inspected),
            ("record market-session decision", market_session_decision_recorded),
            ("do not auto-cancel orders", True),
            ("capture final integrity snapshot", final_integrity_valid),
            ("stop runtime", runtime_stopped),
        )
        checks = tuple(
            PaperStartupChecklist._check(index, name, passed)
            for index, (name, passed) in enumerate(facts, 1)
        )
        blockers = tuple(
            item.reason
            for item in checks
            if item.status is PaperChecklistStatus.BLOCKED
        )
        warnings = (
            ("open venue orders remain; no automatic cancellation performed",)
            if open_orders_remain
            else ()
        )
        return finish_operational_model(
            PaperShutdownReadinessResult,
            {
                "checks": checks,
                "blockers": blockers,
                "warnings": warnings,
                "auto_cancel_orders": False,
                "durable_facts_preserved": True,
            },
            id_field="result_id",
            hash_field="result_hash",
            namespace=NAMESPACES[10],
        )


class PaperOperatorControlService:
    """Route typed requests to formal boundaries; never mutate persistence."""

    _SERVICES = {
        PaperOperatorCommand.REQUEST_START: "PaperRuntimeCoordinator.start",
        PaperOperatorCommand.REQUEST_PAUSE: "PaperRuntimeCoordinator.pause",
        PaperOperatorCommand.REQUEST_RESUME: "PaperRuntimeCoordinator.resume",
        PaperOperatorCommand.REQUEST_STOP: "PaperRuntimeCoordinator.stop",
        PaperOperatorCommand.REQUEST_RECONCILIATION: (
            "ExecutionRecoveryCoordinator.reconcile"
        ),
        PaperOperatorCommand.REQUEST_RECOVERY_CHECK: (
            "PaperRuntimeRecoveryCoordinator.inspect"
        ),
        PaperOperatorCommand.REQUEST_SESSION_CLOSE: (
            "PaperMarketSessionService.transition"
        ),
    }

    def __init__(self) -> None:
        self._audits: dict[object, PaperOperatorAuditRecord] = {}

    def route(
        self,
        control: PaperOperatorControl,
        *,
        readiness: PaperOperationalReadinessEvaluation,
        invoke: Callable[[PaperOperatorControl], None] | None = None,
    ) -> PaperOperatorAuditRecord:
        previous = self._audits.get(control.control_id)
        if previous is not None:
            return PaperOperatorAuditRecord.create(
                control,
                result=PaperOperatorResult.DUPLICATE,
                reason="exact operator request already audited",
                formal_service=previous.formal_service,
            )
        start_or_resume = control.command in {
            PaperOperatorCommand.REQUEST_START,
            PaperOperatorCommand.REQUEST_RESUME,
        }
        if start_or_resume and readiness.status is not (
            PaperOperationalReadinessStatus.READY_FOR_PAPER_ACTIVATION_REVIEW
        ):
            result = PaperOperatorResult.BLOCKED
            reason = "runtime start/resume blocked by operational readiness"
        else:
            result = PaperOperatorResult.ACCEPTED_FOR_FORMAL_SERVICE
            reason = "request accepted for formal service routing"
            if invoke is not None:
                invoke(control)
        audit = PaperOperatorAuditRecord.create(
            control,
            result=result,
            reason=reason,
            formal_service=self._SERVICES[control.command],
        )
        self._audits[control.control_id] = audit
        return audit
