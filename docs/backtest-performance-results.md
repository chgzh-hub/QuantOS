# Backtest Performance Analytics 与结果持久化

M0-19 把确定性回测执行与长期研究结果持久化分开。Backtest Engine 不访问
Repository 或 SQL；结果服务只接收已完成的执行事实，再进行分析与持久化。

## Equity Curve

Engine 继续按 `(timestamp, exchange, symbol)` 处理 Bar。同一 timestamp 的所有
Bar、旧 pending Order、Trade、mark、策略 callback 和 Risk Gate 都处理完后，才
记录一个 EquityPoint。因此多证券同一时刻不会重复采点，且不会改变
next-bar-close 的防作弊语义。

Equity Curve 只包含实际市场 timestamp，不虚构 Config.start 市场事件。初始基准
由 `BacktestConfig.initial_cash` 单独保存。每个 point 包含 UTC timestamp、cash、
market value、equity、realized PnL 和 unrealized PnL；金额与核算事实使用 Decimal。

## Total Return

内部使用比例而非百分数：

```text
total_return = final_equity / initial_equity - 1
```

例如 1000 到 1100 为 `Decimal("0.1")`。

## CAGR

年化收益使用复合年增长率：

```text
years = elapsed_seconds / (365.2425 × 24 × 3600)
CAGR = (final_equity / initial_equity) ** (1 / years) - 1
```

时间跨度取 Equity Curve 的首尾实际市场 timestamp。fractional power 是明确的
analytics float boundary：Decimal 输入显式转 float，有限结果通过
`Decimal(str(result))` 转回，并量化至数据库的 18 位小数；原始核算事实不经过
float。非正时间或非正最终权益没有数学定义时返回 None 和明确 reason。短区间
可能产生很大的年化值，不做人工压制。

## Max Drawdown

Maximum Drawdown 基于组合 Equity，而非单一证券价格：

```text
running_peak = max(previous_peak, equity)
drawdown = equity / running_peak - 1
max_drawdown = min(all drawdowns)
```

结果使用负数语义。`100 → 120 → 90` 的最大回撤为 `-0.25`。

## Daily Equity

DailyEquitySampler 只使用 Dataset Snapshot 中冻结的 Trading Session。每个明确
trading_date 选择最后一个已处理 EquityPoint；没有 Bar 的交易日不虚构数据，
也绝不按 Monday–Friday 或 UTC date 猜交易日。

第一版只为单 Exchange Snapshot 计算日频 Volatility 与 Sharpe。多 Exchange 时
Total Return、CAGR 与 Max Drawdown 仍有效，但日频指标返回 None 和
`multiple_exchanges_not_supported`。

## Volatility

有效日终权益产生日收益：

```text
r_t = E_t / E_(t-1) - 1
annualized_volatility = sample_std(daily_returns) × sqrt(252)
```

252 是 M0-19 固定的分析约定，不声称是每个市场的官方交易日数。少于两个日收益
时返回 None。

## Sharpe

第一版 risk-free rate 固定为 0：

```text
sharpe = mean(daily_returns) / sample_std(daily_returns) × sqrt(252)
```

少于两个日收益、标准差为 0 或多 Exchange 时返回 None 与明确 reason，绝不保存
Infinity。statistics 边界显式使用 float，结果先检查 finite，再以
`Decimal(str(value))` 转回。

## Trade Statistics 与 Turnover

BUY execution 本身不是赢或输。只有 SELL 产生 RealizedPnLEvent：大于 0 为 win，
小于 0 为 loss，等于 0 为 breakeven。Win Rate 为
`wins / (wins + losses)`，breakeven 不进入分母；没有 decisive event 时为 None。

第一版 Turnover 是研究口径：

```text
gross_traded_value = Σ abs(quantity × price)
average_equity = arithmetic_mean(equity_curve_points)
turnover = gross_traded_value / average_equity
```

平均权益为 0 时返回 None。

## Execution Result vs Metrics

`result_hash` 是 M0-18 的 execution/accounting behavior identity，不依赖分析算法或
artifact 文件 hash。`metrics_hash` 是 `ANALYTICS_VERSION=1` 下 canonical metrics
interpretation identity，不包含 run_id、created_at 或数据库 ID。分析规则未来变化
时应提升 analytics version，而不改写旧执行身份。

## Persistence

PostgreSQL 使用三个独立表：

- `backtest_runs`：Run 终态、StrategyVersion、DatasetSnapshot、Config、input 与
  result provenance，以及安全失败摘要。
- `backtest_metrics`：一对一的版本化 NUMERIC(38,18) 指标，未定义指标使用 NULL
  并保存 reason。
- `backtest_artifacts`：相对路径、内容 hash、schema version、record count。

成功 Run 必须同时拥有 Run、Metrics、Equity Curve 和 result JSON。文件先在
staging 写入、验证并原子 finalize，再用一个数据库事务提交三类 metadata；DB
失败只清理本次 UUID Run 目录。文件写入失败不写 DB，已有 Run 目录不覆盖。
FAILED Run 只保存 backtest_runs 的安全错误，不创建 Metrics 或 artifact。

Equity Parquet schema version 为 1，金额列为 `decimal128(38,18)`，timestamp 为
UTC，并保存 quantos schema、run_id、input_hash、result_hash metadata。文件位于
`data/parquet/backtests/<run_uuid>/`，是 Backtest Artifact，不属于 Dataset
Snapshot 数据源，SnapshotDataProvider 不读取它。Equity 与 result JSON 都有独立
SHA-256；读取前验证 hash、schema、版本、行数和路径身份。

## No Production Trades

Backtest 模拟 Signal、OrderIntent、RiskDecision、Order、Trade、Position 和
PortfolioSnapshot 不写现有 production-style 事实表。M0-19 也没有新增 HTTP API、
Redis 业务、EventBus 事件或 Audit enum。

## Metrics Limitations

当前限制包括：

- fee-free（commission 为 0）
- no slippage
- long-only
- no leverage / margin
- no shorts
- no partial fill 或 limit matching
- no dividend cashflow
- no split/corporate-action position quantity transformation
- no optimization、walk forward 或 Monte Carlo
- Sharpe 的 risk-free rate 为 0、年化约定为 252，且只支持单 Exchange 日序列

明确的 FORWARD/BACKWARD Snapshot 指标只代表该 adjustment 口径。不同 adjustment
或 Snapshot 不应被描述为相同输入。

## No Guarantee

这些指标只描述冻结历史数据上的无交易成本模拟。历史回测不代表未来表现，不保证
收益，也不能被解释为真实资金或实盘可复制结果。
