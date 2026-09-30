# M4 Fill to Trade

Each accepted fill deterministically creates at most one existing core `Trade`. Individual partial fills retain their own quantity, price, commission, and execution timestamp. Order filled quantity is updated cumulatively through `OrderLifecycleService`; the fill repository never mutates Order status directly.

Fill, core Trade, TradeExecutionLink, Order lifecycle event, M3-03 accounting state/transition, processing result, and audit record are committed in one PostgreSQL transaction. Injected failures therefore roll back the whole economic unit. M3-03 `PortfolioAccountingEngine` remains the sole cash, position, average-cost, realized-PnL, and commission authority. Synthetic engineering Trade rows are removed after tests.
