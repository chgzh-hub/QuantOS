"""SQLAlchemy ORM models for approved core persistence tables."""

from quantos.persistence.models.backtest import (
    BacktestArtifactORM,
    BacktestMetricsORM,
    BacktestRunORM,
)
from quantos.persistence.models.broker_cancellation import (
    BrokerOrderReconciliationRecordORM,
    OrderCancelAuditRecordORM,
    OrderCancelEventORM,
    OrderCancelRecordORM,
)
from quantos.persistence.models.broker_fill import (
    BrokerFillEventORM,
    FillExecutionAuditRecordORM,
    FillProcessingRecordORM,
    TradeExecutionLinkORM,
)
from quantos.persistence.models.broker_submission import (
    BrokerOrderLinkORM,
    OrderSubmissionEventORM,
    OrderSubmissionRecordORM,
)
from quantos.persistence.models.core import (
    AuditRecordORM,
    IdempotencyKeyORM,
    InstrumentORM,
    OrderIntentORM,
    OrderORM,
    PortfolioSnapshotORM,
    PositionORM,
    RiskDecisionORM,
    SignalORM,
    StrategyApprovalRecordORM,
    StrategyORM,
    StrategySpecificationORM,
    StrategyVersionORM,
    SystemStateRecordORM,
    TradeORM,
)
from quantos.persistence.models.dual_market_configuration import (
    DualMarketOperationalConfigurationORM,
    OperationalProviderValidationAuditORM,
)
from quantos.persistence.models.dual_market_feed import (
    PaperGatewayAuditORM,
    PaperGatewayIdentityORM,
    ProviderInstrumentMappingORM,
)
from quantos.persistence.models.execution import (
    ExecutionAttemptORM,
    ExecutionAuditRecordORM,
)
from quantos.persistence.models.execution_recovery import (
    ExecutionRecoveryAuditRecordORM,
)
from quantos.persistence.models.order_lifecycle import (
    ExecutionOrderLinkORM,
    OrderLifecycleEventORM,
)
from quantos.persistence.models.paper_activation_governance import (
    PaperActivationAuthorityORM,
    PaperGovernanceApprovalEventORM,
    PaperGovernanceApprovalORM,
    RiskAuthorizationRevocationAuditORM,
)
from quantos.persistence.models.paper_feed import (
    PaperInstrumentAllowlistORM,
    PaperMarketFeedAuditORM,
    PaperMarketFeedSessionORM,
)
from quantos.persistence.models.paper_market_session import (
    PaperMarketSessionEventORM,
    PaperMarketSessionORM,
)
from quantos.persistence.models.paper_runtime import (
    PaperRuntimeEventORM,
    PaperRuntimeSessionORM,
)
from quantos.persistence.models.paper_venue import (
    PaperVenueEventORM,
    PaperVenueFillORM,
    PaperVenueOrderORM,
    PaperVenueSessionORM,
)
from quantos.persistence.models.recovery import (
    PortfolioAccountingStateORM,
    PortfolioAccountingTransitionORM,
)
from quantos.persistence.models.risk import (
    RiskAuditRecordORM,
    RiskAuthorizationEventORM,
    RiskAuthorizationORM,
    RiskEvaluationORM,
)


def register_models() -> None:
    """Explicitly document that importing this module registers Base metadata."""


__all__ = [
    "PaperInstrumentAllowlistORM",
    "PaperMarketFeedAuditORM",
    "PaperMarketFeedSessionORM",
    "AuditRecordORM",
    "BacktestArtifactORM",
    "BacktestMetricsORM",
    "BacktestRunORM",
    "BrokerFillEventORM",
    "BrokerOrderReconciliationRecordORM",
    "BrokerOrderLinkORM",
    "ExecutionAttemptORM",
    "ExecutionAuditRecordORM",
    "ExecutionOrderLinkORM",
    "ExecutionRecoveryAuditRecordORM",
    "DualMarketOperationalConfigurationORM",
    "OperationalProviderValidationAuditORM",
    "PaperGatewayAuditORM",
    "PaperGatewayIdentityORM",
    "ProviderInstrumentMappingORM",
    "FillExecutionAuditRecordORM",
    "FillProcessingRecordORM",
    "IdempotencyKeyORM",
    "InstrumentORM",
    "OrderCancelAuditRecordORM",
    "OrderCancelEventORM",
    "OrderCancelRecordORM",
    "OrderIntentORM",
    "OrderLifecycleEventORM",
    "OrderSubmissionEventORM",
    "OrderSubmissionRecordORM",
    "OrderORM",
    "PaperActivationAuthorityORM",
    "PaperGovernanceApprovalEventORM",
    "PaperGovernanceApprovalORM",
    "PaperMarketSessionEventORM",
    "PaperMarketSessionORM",
    "PaperRuntimeEventORM",
    "PaperRuntimeSessionORM",
    "PaperVenueEventORM",
    "PaperVenueFillORM",
    "PaperVenueOrderORM",
    "PaperVenueSessionORM",
    "PortfolioAccountingStateORM",
    "PortfolioAccountingTransitionORM",
    "PortfolioSnapshotORM",
    "PositionORM",
    "RiskDecisionORM",
    "RiskAuditRecordORM",
    "RiskAuthorizationEventORM",
    "RiskAuthorizationORM",
    "RiskAuthorizationRevocationAuditORM",
    "RiskEvaluationORM",
    "SignalORM",
    "StrategyApprovalRecordORM",
    "StrategyORM",
    "StrategySpecificationORM",
    "StrategyVersionORM",
    "SystemStateRecordORM",
    "TradeORM",
    "TradeExecutionLinkORM",
    "register_models",
]
