# M4 to M5 Paper-Trading Handoff

The only legal M5 entry is `READY_FOR_M5_PAPER_TRADING_ENGINEERING`. A future `PaperBrokerAdapter` must implement the broker-neutral submit, status lookup, cancel, and strong fill-event contracts. Paper is conceptually an external venue even when it runs in the same process: it returns typed venue outcomes and never mutates Order, Trade, cash, position, realized PnL, or commission directly.

Paper economic effects must follow `BrokerFillEvent → core Trade → PortfolioAccountingEngine`. Order state changes must go through OrderLifecycleService. Paper cancellation must reuse M4 cancellation/reconciliation and paper restart must reuse M4 recovery.

M5 may introduce `PaperBrokerAdapter`, `PaperAccount`, `PaperExecutionPolicy`, versioned fill/latency/commission models, `PaperMarketContext`, `PaperExecutionScenario`, readiness, and governance activation. It must not create a parallel PaperExecutionEngine, PaperRiskEngine, PaperOrderLifecycleService, PaperPortfolioAccountingEngine, PaperOrder, or PaperTrade truth stack.

Market inputs require an explicit paper market-data authority. A paper account ID is opaque, is not a credential, and must not contain a token, password, API key, or real broker secret. No paper economic assumption is selected by M4-07.
