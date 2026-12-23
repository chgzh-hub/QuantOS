# QuantOS

QuantOS 是一个处于早期开发阶段的个人量化交易系统工程。本仓库包含基础设施、数据治理和确定性研究模拟骨架，但不具备模拟盘、实盘或券商接入能力。

> [!WARNING]
> QuantOS 当前不具备真实交易能力，禁止用于真实资金交易。任何历史模拟结果都不能保证未来收益。

## 环境要求

- macOS（当前开发环境为 Apple Silicon）
- Python `>=3.12,<3.13`
- [uv](https://docs.astral.sh/uv/) 用于 Python 与依赖管理

不要向 macOS 系统 Python 安装 QuantOS 依赖。

## 创建或同步环境

在仓库根目录运行：

```bash
uv sync --all-groups
```

该命令会依据 `pyproject.toml` 和 `uv.lock` 创建或同步项目级 `.venv`。

## 仓库路径 preflight

仓库路径不得包含以空白字符结尾的路径组件。运行本地测试时，pytest 会在收集测试前自动执行通用路径检查；也可以独立运行：

```bash
uv run python tools/check_repo_path.py
```

该检查验证当前 project root 与 Git root 一致，并扫描 repository-owned 配置中的失效历史路径引用。检查不绑定用户名或固定机器路径，因此可在 CI 和其他开发机器运行。

## 启动开发 API

在仓库根目录运行：

```bash
uv run uvicorn apps.api.main:app --host 127.0.0.1 --port 8000
```

当前 API 只用于验证 QuantOS 的基础应用设施：

- `GET /health`：返回服务版本与运行环境等非敏感健康信息
- `GET /ready`：确认应用已经启动且 Settings 可以正常加载

该 HTTP API 不公开回测、风控、订单或持仓操作，也不包含模拟盘、实盘或券商接入能力，禁止用于真实资金交易。

## 本地基础设施

PostgreSQL 与 Redis 通过 Docker Compose 运行，并且端口只绑定到本机回环地址。启动服务：

```bash
docker compose up -d postgres redis
```

查看容器与健康状态：

```bash
docker compose ps
```

停止服务但保留 named volumes 中的本地数据：

```bash
docker compose down
```

`.env.example` 中的数据库密码只是明显的本地开发示例，绝对不能用于生产环境。不要把真实密码写入仓库；如需本地覆盖，请复制为被 Git 忽略的 `.env` 并只保存在自己的电脑上。

Redis 当前只用于连接和 PING 健康检查，没有缓存业务、分布式锁、任务队列或 Pub/Sub。

## 数据库迁移

在 PostgreSQL 健康后运行：

```bash
uv run alembic upgrade head
uv run alembic current
```

Alembic 从 QuantOS Settings 读取数据库配置，`alembic.ini` 不保存真实连接密码。M0-05 的初始迁移为空，不创建任何交易业务表。

## 健康与就绪

- `GET /health`：只表示 API 进程存活，不依赖 PostgreSQL 或 Redis。
- `GET /ready`：真实检查 Settings、PostgreSQL `SELECT 1` 和 Redis `PING`；任一依赖不可用时返回 HTTP 503。

## Core Domain Models

M0-06 建立了后续模块共用的纯领域数据结构：

- Instrument
- Bar 与 Tick
- Signal
- OrderIntent
- RiskDecision
- Order
- Trade
- Position
- PortfolioSnapshot
- Event

这些对象只负责表达和验证领域数据。它们不访问 SQLAlchemy、PostgreSQL、Redis、网络或券商，也不会执行下单、成交、估值或风控计算。详细关系见 [领域模型说明](docs/domain-models.md)。

QuantOS 当前仍然没有策略执行引擎、回测引擎、RiskEngine、Broker 接口或实盘交易能力。

## EventBus 与服务生命周期

M0-07 增加了单进程、内存内、asyncio 驱动的 EventBus。handler 按订阅顺序执行，发生异常时立即停止本次发布并向上报告。EventBus 不使用 PostgreSQL、Redis 或网络，也没有公开 HTTP 发布接口。

同时建立了 ApplicationService 和 ServiceManager 生命周期骨架，用于未来按顺序启动、按反向顺序停止应用服务。当前没有 Strategy、Risk 或 Execution 业务 service。详细设计见 [EventBus 文档](docs/event-bus.md)。

EventBus 当前没有持久化、自动重试、dead-letter queue、Redis Pub/Sub、Kafka 或分布式能力。

## Persistence

M0-08 增加了与领域模型完全分离的 SQLAlchemy ORM、async Repository 和 PostgreSQL migration，用于持久化 Instrument、Signal、OrderIntent、RiskDecision、Order、Trade、当前 Position 和 PortfolioSnapshot 汇总数据。

业务层通过 Repository 接口访问持久化数据，不接触 AsyncSession，也不使用 Active Record。当前没有新增业务 HTTP CRUD API。Bar 与 Tick 尚未进入 PostgreSQL；EventBus 不持久化；Redis 不承担业务缓存。详细设计见 [Persistence 文档](docs/persistence.md)。

## Audit、幂等与系统状态

M0-09 增加了显式、append-only 思路的 AuditRecord、系统组件状态历史，以及以 PostgreSQL 为事实来源的持久化幂等占用。correlation ID 使用 UUID，可在未来 Signal → OrderIntent → RiskDecision → Order → Trade 链路中传递，但不会替代各对象自己的业务主键。

幂等 acquire 使用 `(scope, key)` 联合主键和 PostgreSQL `ON CONFLICT DO NOTHING` 保证跨进程原子性。AuditService 会按敏感 metadata 键进行脱敏，不保存完整领域 payload。禁止把密码、Token、Authorization header、券商凭据或其他 Secret 用作 audit metadata 原值或 idempotency key。

当前没有自动审计全部 Event，没有公开 audit/idempotency/system-state API，没有后台 heartbeat 或清理任务，也没有 Redis 锁、Pub/Sub、Stream、OpenTelemetry 或 response replay。详细设计见 [Audit 与幂等文档](docs/audit-idempotency.md)。

## 策略治理安全闸门

M0-10 只增加 Strategy、StrategyVersion、受控 StrategySpecification、稳定 hash、状态机和人工 ApprovalRecord。Codex、AI、system、automation 均不能批准策略；只有 PAPER 状态可由明确的人类 actor 批准。每个审批动作与 AuditRecord 在同一个 PostgreSQL 事务中写入，并共享 correlation ID。

`BACKTESTED`、`PAPER` 和 `APPROVED` 当前都只是治理流程状态：没有 Backtest Engine、Paper Trading、RiskEngine、ExecutionEngine、Broker 或真实交易能力。`APPROVED` 和 `Live Eligible` 也不等于系统已经允许真实交易。格式示例 `strategy_specs/example_strategy.yaml` 不具有投资意义。详细规则见 [Strategy Governance 文档](docs/strategy-governance.md)。

## 市场数据契约

M0-11 增加 provider-neutral 的 async DataProvider、不可变请求/结果、显式 TradingSession、MemoryDataProvider，以及 Bar/Instrument 数据质量报告。Strategy 未来只能依赖 QuantOS DataProvider；外部供应商数据必须经过 Adapter 和标准化，供应商 SDK 字典不能直接进入 Strategy。

MemoryDataProvider 仅使用调用方明确传入的内存数据，不联网、不访问 PostgreSQL 或 Redis，不自动 forward fill、不填补缺失 Bar，也不根据 Monday-Friday 猜测交易日。HistoricalBarsRequest 统一使用 `start <= timestamp < end`。本阶段没有真实数据源、行情表、Redis 行情缓存、pandas/polars/numpy/pyarrow/DuckDB、行情 API 或实时 BAR/TICK 发布。详细规则见 [Market Data Contracts 文档](docs/data-contracts.md)。

## 本地历史行情 DataHub

M0-12 增加版本化 Parquet 标准 Bar、按交易所/周期/年月分区的 LocalBarStore、原子 manifest、SHA-256 完整性检查、lineage，以及内部参数化 DuckDB 查询。未复权历史 Bar 继续由 LocalBarStore 提供；Tick 仍明确不支持。

写入前必须通过 BarQualityValidator。同一 Bar identity 的完全相同数据为幂等 no-op，不同 OHLCV 会拒绝且绝不覆盖。Strategy 不能直接访问 Parquet 路径或执行 DuckDB SQL。第一版仅支持单 writer，不连接真实供应商、不创建历史 Bar 数据库表、不使用 Redis 锁/缓存，也不公开 DataHub HTTP API。详见 [Local DataHub 文档](docs/local-datahub.md)。

当前依然没有 Strategy、Backtest Engine、RiskEngine、Broker、模拟盘或实盘交易能力。

## 标准行情导入管线

M0-13 增加 Raw Bar → Adapter → Normalizer → Quality Gate → Staging → LocalBarStore → Manifest/Lineage 的显式导入边界。`MemoryBarAdapter` 只接收合成或本地测试数据，不联网；`STRICT` 默认整批失败，`ALLOW_PARTIAL` 会明确报告每条被拒记录。一次导入的 UUID 会贯穿结果、lineage 和 manifest，且不能重复完成。

跨分区数据先写入 DataHub 根目录内的 `.staging/<ingestion_id>`，完整验证后才移动正式文件并原子更新 manifest。manifest 更新失败会回滚已经移动的正式文件。数据内容幂等与 ingestion ID 幂等是两套独立规则：相同数据使用新 ID 可以成功并记为 skipped，相同 ID 不能成功两次。

当前没有真实供应商、网络请求、Tick ingestion、scheduler、自动重试、streaming 或多 writer 支持，也没有新增 PostgreSQL/Redis 业务逻辑、HTTP API、Audit 或 EventBus 广播。详见 [Data Ingestion 文档](docs/data-ingestion.md)。

Strategy 未来仍只能通过 DataProvider 读取已经成功导入的标准数据，不能读取 Raw 记录、供应商响应、Parquet 路径或 DuckDB。

## Reference Data 基础

M0-14 明确 PostgreSQL 现有 `instruments` 表是唯一 authoritative Instrument Master，并通过 `InstrumentReferenceService` 封装 Repository；没有创建第二份 Instrument Parquet、数据库表或 migration。Trading Calendar 使用独立版本化 Parquet Store，按 exchange/year 保存明确 session，并提供闭区间查询、`is_trading_day`、前一/后一交易日查询。

交易日历不根据 weekday 自动补齐，不从 UTC timestamp 猜 trading date，不内置真实交易所 timezone registry。写入前执行严格质量门；重复、UUID 重绑定、同名冲突、时间倒置和 session overlap 会拒绝。分区文件通过 staging、旧文件 backup、manifest-last 和失败回滚安全替换。

`ParquetDataProvider` 现在统一注入 LocalBarStore、Calendar Store 和 InstrumentReferenceService，对调用者提供 Bars、Calendar 和 Instrument Domain 对象，同时隐藏 Parquet/DuckDB/PostgreSQL 实现。Reference Adapter 仅有离线 synthetic 内存版本，不连接真实供应商。详见 [Reference Data 文档](docs/reference-data.md)。

M0-14 本身没有真实 Reference 下载、Calendar API、Redis Reference 缓存、策略、回测、风控、模拟盘、实盘或券商接入。

## Corporate Action 与历史价格复权

M0-15 增加不可变 CorporateAction 与累计 AdjustmentFactor、独立版本化 Parquet Reference Store，以及只负责数据转换的 BarAdjustmentService。统一公式为 `adjusted_price = raw_price * factor`；FORWARD 与 BACKWARD 因子分别存储，Provider 不取倒数猜测另一种口径。

Bar 的交易日必须通过明确 TradingSession 解析，不能使用 UTC date 猜测。只选择 `effective_date <= trading_date` 的最新累计因子；缺 Calendar 或缺因子都会失败，不默认 factor=1。复权只乘 OHLC，volume 保持原值；使用 Decimal 保留精度，不按 tick_size 自动舍入。

`ParquetDataProvider` 始终支持 NONE，只有显式注入 Adjustment Factor Store 时才声明 FORWARD/BACKWARD。复权创建新 Bar 并通过质量门，不会修改或覆写 LocalBarStore 中的 raw Bar。PostgreSQL Instrument 仍是权威身份来源；没有新增数据库表或 migration。详见 [Corporate Action 与复权文档](docs/corporate-actions-adjustments.md)。

当前没有真实 Corporate Action/Factor 供应商、自动真实因子计算、复权 Bar 持久化、策略、回测、风控、订单、模拟盘、实盘或券商接入。

## Dataset Snapshot 与可复现研究基础

M0-16 增加 `DatasetSnapshot`、稳定内容 hash、原子 Snapshot Store、`DatasetSnapshotBuilder` 和 `SnapshotDataProvider`。未来研究运行必须显式绑定 Snapshot；Snapshot Provider 只读取被锁定的 Bar、Calendar、Adjustment Factor 和冻结 Instrument，不会读取 current manifest 寻找替代数据。

PostgreSQL `instruments` 仍是当前 authoritative Instrument Master；`snapshots/<UUID>/instruments.json` 只是不可变历史研究副本，不构成第二个权威来源。Reference manifest 已升级为 v2，Calendar、Corporate Action 和 Factor 的新版本使用新物理文件，旧文件不会被原地覆盖或自动删除。

当前 `ParquetDataProvider` 面向 active DataHub，适合数据准备；未来 Backtest 必须使用 `SnapshotDataProvider`。Snapshot 缺失、hash 漂移、schema/count 不符、越界请求或 symlink 逃逸都会 fail closed，绝不 fallback 到最新数据。

详细设计见 [Dataset Snapshot 文档](docs/dataset-snapshots.md)。

本阶段仍然没有 Backtest Engine、策略运行、Portfolio Accounting、RiskEngine、Broker、模拟盘、实盘、真实数据下载、Snapshot HTTP API、Redis Snapshot 逻辑或 EventBus 自动发布。

## 确定性 Backtest Foundation

M0-17 增加 Snapshot-only、同步的最小回测运行骨架。`BacktestService` 从权威 StrategyVersion 和 DatasetSnapshot 构造不可伪造的 provenance；StrategyVersion + DatasetSnapshot + BacktestConfig 生成稳定 `input_hash`，每次执行仍有独立 UUID `run_id`。

市场时间只由 `BacktestClock` 从当前 Bar 推进。Strategy Context 只暴露当前冻结 Bar、Instrument、配置和不含路径的 Dataset provenance，不暴露 DataProvider、Future Bars、文件系统、DuckDB、数据库、Redis 或 Broker。多证券按 `(timestamp, exchange, symbol)` 确定性排序；相同输入与输出得到相同 result hash。

M0-17 只在内存中收集 Signal 与 OrderIntent；M0-18 在该边界后增加最小模拟闭环。

详细契约见 [Backtest Foundation 文档](docs/backtest-foundation.md)。

## Portfolio Accounting 与 Execution Simulation

M0-18 使用明确的 `NEXT_BAR_CLOSE` 语义：策略观察 Bar T 后产生的
OrderIntent，最早只能在同一 `(symbol, exchange, timeframe)` 的下一根实际
可用 Bar close 成交，绝不在 Bar T 成交。Intent 必须先经过最小
`BacktestRiskGate`；只有 `QUANTITY` + `MARKET` 可以进入模拟 pending Order。

模拟为 long-only、cash-only、单基础币种、无杠杆、无做空、无 partial fill；M1-03
在此基础上增加显式 synthetic 手续费与滑点假设。现金、平均成本、已实现/未实现
盈亏与 equity 全部使用 Decimal；
Order、Trade、PortfolioSnapshot 仅存在于运行内存，不写业务表。详见
[Backtest Execution and Accounting 文档](docs/backtest-execution-accounting.md)。

## Performance Analytics 与 Backtest Results

M0-19 在内存回测完成后建立独立的研究结果边界：Engine 每处理完一个全局
timestamp 的全部证券 Bar，只产生一个不可变 EquityPoint。`PerformanceAnalyzer`
仅使用本次执行已产生的 Equity、Trade、SELL RealizedPnLEvent 与 Snapshot Trading
Calendar，不重新读取 Current DataHub，也不重新执行订单逻辑。

PostgreSQL 只保存 `backtest_runs`、`backtest_metrics` 与
`backtest_artifacts` 元数据；Equity Curve 使用带 SHA-256 完整性校验的 Parquet，
位于 `data/parquet/backtests/<run_uuid>/`。模拟 Order、Trade、Position 不写入生产
交易事实表。`result_hash` 表示执行/核算行为，`metrics_hash` 表示版本化分析解释，
两者不会混为一个身份。

当前指标基于 long-only、cash-only、无杠杆的历史模拟，并直接反映所声明的 synthetic
执行成本；ZERO 仅为 frictionless baseline。不具备 HTTP 回测 API、模拟盘、实盘或
券商能力，也绝不代表或保证未来收益。
详见 [Backtest Performance Results 文档](docs/backtest-performance-results.md)。

## Point-in-Time History 与 Strategy Indicators

M0-20 增加 Snapshot-bound 的只读 BacktestHistory。Strategy 只能按明确
InstrumentKey 和 Bar-count lookback 读取 BacktestClock 当前时点以前的数据。

相同 timestamp 的多证券 Bar 在 callback 前整批可见；T 时点产生的新 Intent
仍只能在下一根 timestamp 大于 T 的 eligible Bar 成交。运行前 Snapshot 历史只
进入 warmup history，不触发 callback、订单、成交、Portfolio 或 EquityPoint。

当前提供 Decimal SMA、EMA、population rolling std、rolling high/low、
period return 与 simple returns；历史不足时显式 not ready，不缩短窗口。
当前仍无真实投资策略、参数优化、模拟盘、实盘、Broker 或新增 HTTP API。

详见 [Backtest History 与 Indicators 文档](docs/backtest-history-indicators.md)。

## Strategy Runtime 与参数绑定

M0-21 增加显式注册、版本固定的 Strategy Runtime。正式回测入口从已归档的
StrategyVersion 与 StrategySpecification 解析 Runtime，执行严格类型的参数绑定，
并为每次运行创建全新的策略实例。Runtime 版本与规范化参数哈希纳入回测输入身份。

当前不加载第三方策略代码，不使用 `eval`、`exec`、动态导入或插件扫描；Runtime
Registry 仅管理随应用发布并经过审查的可信代码，它不是 Python 安全沙箱。当前仍无
真实投资策略、参数优化、模拟盘、实盘、Broker 或新增 HTTP API。

示例规范见 `strategy_specs/example_strategy.yaml`，详细边界见
[Strategy Runtime 文档](docs/strategy-runtime.md)。

## M1 Baseline Strategy Research

M1-01 首次加入两个正式但仅限研究的 Runtime：固定数量的
`BuyAndHoldBenchmark`，以及参数固定、规则透明的 `SimpleTrendFilterResearch`。
两者必须使用相同 immutable DatasetSnapshot 与 BacktestConfig，并完整经过
Runtime Factory、Risk、NEXT_BAR_CLOSE Execution、Accounting、Metrics、Artifacts
和 PostgreSQL persistence。Benchmark 不使用首尾价格收益捷径。

研究系统只输出 Strategy、Benchmark 和逐项 delta，不生成综合评分，也不自动判断
策略“有效”。本阶段只使用 synthetic data，不做参数优化，不改变 Strategy 审批状态，
不具备模拟盘、实盘、Broker 或 HTTP Research API。详见
[Baseline Strategy Research 文档](docs/strategy-research-baseline.md)。

## M1 Out-of-Sample Research Validation

M1-02 增加不可变的 chronological ResearchDatasetPlan，并从同一个冻结 Base
DatasetSnapshot 派生 Development、Validation 和 Out-of-Sample child Snapshots。
切片只引用 Base Snapshot 已锁定的组件，不重新读取 Current DataHub。每段分别运行
固定 StrategyVersion 与固定 Benchmark，共形成六个独立 Backtest Runs。

评价前历史 Bar 只用于指标 warmup，不触发 callback、订单、成交、Portfolio 变化或
Metrics。三个 split 不共享运行状态，参数、Runtime provenance 和非时间回测设置保持
一致。系统不搜索最佳参数、不生成综合评分、不自动批准策略；查看 OOS 后修改策略必须
创建新 StrategyVersion 和新 Experiment。详见
[Research Validation 文档](docs/research-validation.md)。

## M1 Transaction Cost 与 Robustness Stress

M1-03 将明确的 `ExecutionCostConfig` 纳入 Backtest 行为输入和 input hash。模拟执行
继续使用 NEXT_BAR_CLOSE reference close，方向性 BPS 滑点先形成不利 fill price，
比例手续费再进入 cash、平均成本和净已实现盈亏；所有计算保持 Decimal。成本摘要
只用于归因，不会在 Metrics 再扣一次。

研究压力协议预先固定 ZERO、BASE、ADVERSE，并对 Development、Validation、
Out-of-Sample 全部运行；每个 split/scenario 的 Benchmark 与 Strategy 使用完全相同
成本假设，共 18 个串行 Backtest Runs。系统不做成本搜索、break-even 分析、策略
重调、综合 robustness 标签或自动审批。示例费率仅为 synthetic engineering
assumptions，不是现实市场费率。详见
[Transaction Cost Research 文档](docs/research-transaction-costs.md)。

## M1 Walk-Forward Temporal Robustness

M1-04 在同一个 immutable Base DatasetSnapshot 上声明多个连续、互不重叠的
evaluation windows。每个窗口只把此前的 context Bars 用于 point-in-time history
和指标 warmup；正式 callback、交易、Portfolio、equity curve 与 Metrics 仅覆盖该
窗口的 evaluation 范围。

所有窗口使用相同 StrategyVersion、Runtime、参数哈希、Benchmark、回测设置和一个
预先声明的成本场景，并在每个窗口重新创建全部运行状态。系统保留跑输和亏损窗口，
不调参、不选择最佳窗口、不生成评分或自动审批。当前仅以 synthetic data 验证时间
框架，短窗口年化指标可能极端，不构成真实市场结论。详见
[Walk-Forward Research 文档](docs/research-walk-forward.md)。

## M1 Parameter Sensitivity 与 Anti-Optimization

M1-05 在 M1-04 的同一组冻结 Walk-Forward 窗口上，只扰动一个预先声明的参数：
`sma_period=4/5/6`，依次表示 LOWER、BASELINE、UPPER；`quantity=1` 及其余
Specification、Runtime、代码、Git、Dataset、Benchmark 与成本假设完全固定。每个
参数值对应独立的 TESTING StrategyVersion/StrategySpecification。

每个窗口只运行一次 Benchmark，再按固定语义顺序运行三个参数版本。系统完整保留
每个窗口的原始 Metrics、相对 Benchmark 结果及相对 baseline 的差异事实，不搜索、
排名、推荐或自动替换参数，也不改变治理状态。当前仍仅使用 synthetic data，不做
统计推断，不构成真实市场结论。详见
[Parameter Sensitivity Research 文档](docs/research-parameter-sensitivity.md)。

## M1 Real-Market Research Data Foundation

M1-06 增加单一只读 Alpha Vantage raw 日线 Adapter、显式 SPY/ARCX Instrument
映射、冻结请求与 request/content hash、交易日历收盘时间转换、覆盖率事实报告及原子
导入服务。外部数据必须经过既有 Normalizer、Quality、Instrument Master、LocalBarStore
与 DatasetSnapshot 边界后，才能由 SnapshotDataProvider 提供给研究系统。

默认测试使用固定 Provider-shaped fixture，不依赖公网。实际访问仅接受环境变量中的
凭据；当前 smoke 只以固定 sma_period=5 和 synthetic BASE cost 验证 Benchmark/Trend
链路，不调参、不选股、不产生投资结论，也不具备 Broker、模拟盘或实盘能力。详见
[Real-Market Research Data 文档](docs/real-market-research-data.md)。

M1-07 已在固定 2026-08 SPY/ARCX 区间完成真实 Alpha Vantage schema 验证、
21 根 raw/NONE 日线原子导入、幂等重导、DataHub integrity、持久化 Snapshot、
磁盘重载与无 Provider 注入的离线 Benchmark/Trend smoke。真实数据和 Snapshot
保留在本地且受 Git ignore；研究结果只用于数据链路审计，不表示策略批准或未来收益。

M1-08A/B 增加只读 Tiingo Adapter，并在固定 2022-2024 SPY/ARCX 范围完成
753 根 raw/NONE 日线、显式 NYSE/ARCX 日历、12 条现金分红事实、幂等持久化、
双 Snapshot 确定性、磁盘重载与离线查询。Alpha Vantage 保留为 secondary/reference
Provider。M1-08A/B 交付时，多年 Snapshot 可归档，但因 Portfolio 尚未支持
dividend cashflow，研究资格为 blocked_corporate_actions；该阶段未执行策略或绩效计算。详见
[Tiingo Multi-Year Data 文档](docs/tiingo-multi-year-research-data.md)和
[Dataset Qualification 文档](docs/real-market-dataset-qualification.md)。

M1-09 增加 frozen Snapshot Corporate Action ledger，以及 CASH_DIVIDEND、SPLIT、
REVERSE_SPLIT 的 Decimal Portfolio 账务。现金分红独立计入 dividend income；拆并股
变换数量与平均成本并保持总成本基础。显式账务仅允许 raw/NONE Snapshot，缺失、篡改、
不支持 action 或 split 日存在 pending order 时均 fail closed。SPY 2022-2024 Snapshot
已离线重新资格评估，不执行策略或绩效计算。详见
[Corporate-Action Portfolio Accounting 文档](docs/corporate-action-portfolio-accounting.md)。

M1-10A 在不改变 2022/2023/2024 正式研究边界和固定策略参数的前提下，
仅新增 2021-12 的 22 根真实 SPY warmup Bars、权威 ARCX sessions 与 1 条
Context 分红事实。新 Base Snapshot 已完成双 UUID 同 hash、离线重载、完整性和
WarmupRangeResolver 五根严格前置 Bar 验证；该阶段当时未执行任何策略、Benchmark 或绩效计算，
2024 在 M1-10 执行前仍未观察。详见
[Real-Market Warmup Context 文档](docs/real-market-warmup-context.md)。

M1-10 使用新 Base Snapshot 完成固定 DEV/Validation/OOS 顺序的两轮离线研究，
共持久化 12 个不同 Backtest Run；对应 input/result/metrics/comparison、Child
Snapshot 和实验结果哈希完全一致。2024 OOS 只在 seal 验证后最后执行，Provider
calls 为 0，生产交易事实增量为 0。全部负面结果原样保留，没有调参、排名或批准。
`2024 has now been observed` 已作为本地研究工件持久化。详见
[First Governed Real-Market OOS Research 文档](docs/first-real-market-oos-research.md)。

M1-11 增加 long-only、cash-only、single-asset 的 `TARGET_PERCENT` 仓位 sizing
基础设施。目标比例只在下一根 eligible Bar 使用当时的 Portfolio Equity、实际模拟
成交价、滑点、佣金与 lot size 转换为可执行数量；100% 目标允许合法现金余量，绝不
借款或产生负现金。历史 quantity runtimes 保持不变，新行为使用独立 Benchmark 和
Trend runtime identity。本阶段仅使用 synthetic fixture 验证，没有执行新的真实策略
研究、Provider 调用或 2025 数据访问。详见
[Portfolio Position Sizing 文档](docs/portfolio-position-sizing.md)。

M1-12 在获取任何 2025 SPY price 或策略结果之前，冻结
`StrictHoldoutResearchProtocol`、两个独立 `TESTING` governed versions、成本、
execution、TARGET_PERCENT sizing、Corporate Action、Metrics、Qualification gates
和解释边界。Artifact-backed `RESERVED_UNOBSERVED` reservation 会由普通研究服务
自动发现并阻断重叠研究。2024 状态为 previously observed；2025 仍为
`NOT_FETCHED`。本阶段 Provider calls、Backtest Run、Metrics 和生产交易事实增量均为
0。详见
[2025 Strict Holdout Pre-Registration 文档](docs/2025-strict-holdout-preregistration.md)。

M1-13 仅在冻结协议完整性通过后，通过 Tiingo 获取固定 2025 SPY/ARCX
raw/NONE 数据，使用权威 ARCX 日历验证完整 coverage，持久化至 DataHub，并绑定
不可变 Holdout Dataset Snapshot。成功后状态只从 `NOT_FETCHED` 转为
`FETCHED_NOT_EVALUATED`；本阶段不调用 Strategy、Benchmark、Backtest 或 Metrics，
也不检查价格表现。详见
[2025 Strict Holdout Dataset 文档](docs/2025-strict-holdout-dataset.md)。

M1-14 通过只绑定上述 Frozen Protocol 与 Bound Dataset 的专用授权执行正式
2025 Strict Holdout。执行 Seal 在首个正式 Bar 前生成；Benchmark 完成后不会单独
暴露表现，只有 Benchmark、Strategy、Metrics 与 Comparison 全部成功才创建唯一
Observation 并把状态转为 `EVALUATED`。随后的一次 deterministic replay 仅验证
可复现性，不是第二次 unseen OOS。整个流程只读取 Frozen Snapshot，Provider calls
为 0，生产交易事实和 Strategy 治理状态均未改变。结果仅记录预注册事实，不构成
策略批准、投资建议或未来收益承诺。详见
[2025 Strict Holdout Execution 文档](docs/2025-strict-holdout-execution.md)。

M1-15 只对 M1-14 已观察正式事实进行离线 post-mortem：解释 exposure、cash state、
SMA5 transitions、trade cycles、turnover、execution cost、dividend capture、月度事实与
risk-return tradeoff。它不运行新 Backtest、不构造零成本反事实、不调参，也不改变
2025 的 `EVALUATED` 状态、治理状态或历史哈希。详见
[2025 Holdout Post-Mortem 文档](docs/2025-holdout-post-mortem.md)。

M1-16 将 M1-14/M1-15 已观察事实转化为 5 个彼此分离、可证伪且仍为
`PROPOSED` 的未来研究假设，并用确定性 Ledger/Template 固定来源、允许与禁止的
后续变更、独立数据要求和机制指标。2026 因历史 M1-07 已观察 2026-08 真实 smoke，
登记为 `CONTAMINATED / PARTIALLY_EVALUATED`；2027 保留为
`NOT_FETCHED / NOT_OBSERVED` 的下一完整年度 strict holdout candidate。本阶段不运行
Backtest、不计算新 Metrics、不获取或读取 2026/2027 价格，也不创建 StrategyVersion。
详见 [Post-Holdout Research Hypotheses 文档](docs/post-holdout-research-hypotheses.md)。


M1-17 使用固定 Tiingo Provider、`SPY/ARCX`、`QQQ/XNAS`、`IWM/ARCX` 完成
2009-12 至 2021-12 的 raw/NONE 数据获取和 39 个 Instrument-year coverage 门禁。
Development 与 Validation 各自拥有带 context-only warmup 的不可变 Snapshot；新
Validation Snapshot 通过 companion binding 显式选择已审核的 SPY 2021-12-17
canonical v2，旧 Parquet 与旧 Snapshot 仍保持 v1。Foundation Binding 同时固定
M1-16 Ledger、两个 Snapshot、Qualification、Revision Registry 和两个 revision
binding 的哈希。本阶段未运行 Strategy、Benchmark、Backtest 或 Metrics；2027 仍为
`NOT_FETCHED / NOT_OBSERVED`。详见
[Independent Research Dataset Foundation 文档](docs/independent-research-dataset-foundation.md)。

M1-18 在打开 Development 策略结果前冻结 Signal Persistence 假设、候选集
`confirmation_bars ∈ {1,2,3}`、完整三证券 Universe、成本、执行、企业行动、
机制指标与选择规则。M1-19 随后仅从冻结 Development Snapshot 离线执行 9 个
独立策略实验和 3 个经济上下文 Benchmark，并完成同规模确定性重放。候选 2 与 3
均在三个证券上满足 transitions、short-cycle ratio、turnover、cost 不增加；依照
预注册的较小行为变化规则选中 `confirmation_bars=2` 作为可能进入 Validation 的
候选。该选择不基于收益或 Sharpe，不批准策略，也没有打开 2018–2021 Validation
行情。Development 现已登记为
`OBSERVED_FOR_SIGNAL_PERSISTENCE_DEVELOPMENT`；Validation 仍为
`VALIDATION_RESERVED_UNOPENED`，2027 仍为 `NOT_FETCHED / NOT_OBSERVED`。详见
[Signal Persistence Development Results](docs/signal-persistence-development-results.md)。

M1-20 在消费任何 2018–2021 Validation 策略 Bar 之前，仅为 Development 已选定的
`confirmation_bars=2` 冻结不可变 Validation Protocol 并创建 `SEALED_UNOPENED`
语义的 Seal。`confirmation_bars=1` 只作为预注册的固定机制 comparator，不能重新
参与候选选择；Candidate 3 明确禁止作为救援候选。当前尚未执行任何 Validation
Strategy、Benchmark 或 Metrics，StrategyVersion 仍为 `TESTING`，2027 仍保持
`NOT_FETCHED / NOT_OBSERVED`。详见
[Signal Persistence Validation Protocol](docs/signal-persistence-validation-protocol.md)。

M1-21 在不可变 execution authorization 写入并重新验证后，才首次消费 2018–2021
Validation 策略 Bar。固定的 Candidate 2、Comparator 1 与 Benchmark 三证券矩阵共
9 runs，并以同一完整矩阵完成一次确定性 replay；3/3 证券均满足预注册的四项机制
non-increase 规则，因此唯一决定为 `MECHANISM_CONFIRMED`。经济结果仅作描述，未
参与机制判断；Candidate 3、Provider、2027、生产交易事实与治理状态均未改变。
2018–2021 现在永久登记为该假设的已观察 Validation，但这不构成策略批准或交易
授权。详见
[Signal Persistence Validation Results](docs/signal-persistence-validation-results.md)。

M1-22 仅从冻结的 M1-19 Development 与 M1-21 Validation Artifact 综合证据，
没有运行 Strategy、Benchmark、Backtest 或 Metrics。Signal Persistence 机制在两个
独立时期均为 3/3 supported，因此 replication 状态为 `REPLICATED`；但经济表现跨
标的与时期混合、六组 fully invested Benchmark 回报均更高，且模型成本负担仍然
显著，所以 strict-holdout readiness 为
`DEFER_STRICT_HOLDOUT_PREREGISTRATION`。DEFER 不允许继续调整 Candidate 2，也不
表示策略批准；2027 仍为 `NOT_FETCHED / NOT_OBSERVED`。详见
[Signal Persistence Evidence Synthesis](docs/signal-persistence-evidence-synthesis.md)。

M1-23 已将 Hypothesis 1 正式归档为
`MECHANISM_REPLICATED_STRICT_HOLDOUT_DEFERRED`：Candidate 2 在原假设下冻结，
Candidate 3 仍不允许执行，StrategyVersion 仍为 `TESTING`，且没有消耗 2027。
Hypothesis 2 `Holding Constraint` 已建立独立机制与污染披露边界，状态仅为
`READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE`；尚未选择候选参数、创建新
StrategyVersion 或执行任何研究。详见
[Signal Persistence Research Closure](docs/signal-persistence-research-closure.md)
和
[Holding Constraint Research Readiness](docs/holding-constraint-research-readiness.md)。

M1-24 已在任何 Holding Constraint 真实市场 Development 执行之前，冻结独立
runtime、唯一变量 `minimum_holding_bars`、候选集 `{0,2,3}`、off-by-one
计数、机制指标和选择规则。唯一新增 StrategyVersion 保持 `TESTING`，协议状态为
`HOLDING_CONSTRAINT_DEVELOPMENT_RESERVED`；尚未执行 Development、Validation、
Benchmark 或 Metrics，2027 仍为 `NOT_FETCHED / NOT_OBSERVED`。详见
[Holding Constraint Development Protocol](docs/holding-constraint-development-protocol.md)。

M1-25 按冻结协议从唯一 Development Snapshot 离线完成 9 个 Holding Constraint
Strategy runs、3 个 Benchmark runs，并完成同规模 deterministic replay。Candidate 2
在 SPY、QQQ、IWM 均满足五项机制标准；Candidate 3 在 SPY、QQQ 满足，但 IWM
执行成本高于 Candidate 0。两者都通过 2/3 门槛，因此严格按较小行为变化规则选择
`minimum_holding_bars=2`。选择不由收益或 Sharpe 覆盖，StrategyVersion 仍为
`TESTING`；Holding Constraint Validation 尚未执行，2027 仍为
`NOT_FETCHED / NOT_OBSERVED`。详见
[Holding Constraint Development Results](docs/holding-constraint-development-results.md)。

M1-26 在任何 Holding Constraint Validation Strategy Bar 被消费前，冻结了
Candidate 2、Candidate 0 固定 comparator、三证券矩阵、机制判定、异常规则和精确
访问身份，并完成不可变 Protocol 与 `VALIDATION_PROTOCOL_SEALED_UNOPENED` Seal
的落盘复读。Candidate 3 仍禁止作为救援候选；本阶段没有创建 execution
authorization，没有执行 Validation Strategy、Comparator、Benchmark、Backtest 或
Metrics。Holding Constraint Validation 仍为
`NOT_EXECUTED_FOR_HOLDING_CONSTRAINT`，2027 仍为
`NOT_FETCHED / NOT_OBSERVED`。详见
[Holding Constraint Validation Protocol](docs/holding-constraint-validation-protocol.md)。

M1-27 在精确 Authorization 写盘并复读后，首次执行 Holding Constraint 的
2018–2021 hypothesis-specific Validation。固定 Candidate 2、Comparator 0 与
Benchmark 的 3+3+3 formal matrix 及完整 replay 均一致；SPY、QQQ、IWM 为 3/3
mechanism supported，结论为 `MECHANISM_CONFIRMED`。该区间现永久登记为
`OBSERVED_FOR_HOLDING_CONSTRAINT_VALIDATION`，但并非 globally unseen strict
holdout。经济证据仅作描述，Candidate 3 与 Signal Persistence 均未执行；这不是
Strategy Approval、PAPER/LIVE readiness，也未开始 2027。详见
[Holding Constraint Validation Results](docs/holding-constraint-validation-results.md)。

M1-28 仅综合冻结的 M1-25 Development 与 M1-27 Validation Artifact，没有运行
Strategy、Benchmark、Replay、Backtest 或 Metrics。Holding Constraint Candidate 2
在两个独立时期均为 3/3 mechanism supported，因此 replication 为 `REPLICATED`；
但经济证据跨期、跨标的和指标混合，6/6 fully invested Benchmark 回报更高，且绝对
交易成本负担仍然显著，所以 future strict-holdout readiness 为
`DEFER_FUTURE_STRICT_HOLDOUT_PREREGISTRATION`。Candidate 2 现已冻结且不得继续
调参；这不构成策略批准或 PAPER/LIVE 授权，也没有开始或访问 2027。详见
[Holding Constraint Evidence Synthesis](docs/holding-constraint-evidence-synthesis.md)。

M1-29 已将 Hypothesis 2 `Holding Constraint` 正式封存为
`MECHANISM_REPLICATED_FUTURE_HOLDOUT_DEFERRED`：Candidate 2 冻结，Candidate 3
仍不允许执行，StrategyVersion 保持 `TESTING`，未来 strict holdout 仍为 DEFER。
随后从 M1-16 正式 Ledger 加载第三顺位 `Exposure Control`；Ledger 尚未定义唯一
控制变量、固定/动态 exposure、ON/OFF target 及 entry/exit/signal 语义，因此
readiness 严格判定为 `NOT_READY`。未选择候选参数，未执行 Exposure Control，也未
访问 2027。详见 [Holding Constraint Research Closure](docs/holding-constraint-research-closure.md)
与 [Exposure Control Research Readiness](docs/exposure-control-research-readiness.md)。

M1-30 保留 M1-29 的 `NOT_READY` 作为不可变历史事实，并通过明确标记为
architecture-approved supplement 的规范解决 Exposure Control 六项歧义。唯一变化维度
为固定的 `off_state_target_percent`：SMA5 ON 仍映射 100%，OFF 映射该固定比例；
不引入 Signal Persistence、Holding Constraint、波动率或其它动态输入。本阶段未选择
任何非零 candidate，未执行真实研究，重新评估结果为
`READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE`，这只表示可以进入协议冻结设计，不表示
Development 已执行。详见
[Exposure Control Semantic Specification](docs/exposure-control-semantic-specification.md)
与 [Exposure Control Readiness Amendment](docs/exposure-control-readiness-amendment.md)。

M1-31 已冻结 Exposure Control Development Protocol：独立 runtime
`simple_trend_filter_exposure_control_target_percent@1.0.0` 只改变固定的
`off_state_target_percent`，formal candidates 为 `{0, 0.25, 0.50}`，并以
机会成本不劣于 Candidate 0、波动率与最大回撤不劣于 fully invested Benchmark
作为预注册 tradeoff 判断。若 0.25 与 0.50 都通过，必须选择较小变化 0.25；
Return、Sharpe、CAGR 不得覆盖该规则。当前仅为
`EXPOSURE_CONTROL_DEVELOPMENT_RESERVED`，真实 Exposure Control Development 尚未
执行。详见 [Exposure Control Development Protocol](docs/exposure-control-development-protocol.md)。

M1-32 已按冻结协议完成 Exposure Control Development：正式矩阵为 SPY、QQQ、IWM
乘以 `{0, 0.25, 0.50}`，另有三个 fully invested Benchmark，并完成确定性 Replay。
0.25 的跨标的 tradeoff 支持为 0/3，0.50 为 1/3，均未达到至少 2/3 的预注册
门槛，因此选择结果为 `NONE`。Exposure Control Validation 仍为
`NOT_EXECUTED_FOR_EXPOSURE_CONTROL`，不得因收益、Sharpe 或 CAGR 排名覆盖该结论；
本结果不构成 Strategy Approval 或 PAPER/LIVE 授权。详见
[Exposure Control Development Results](docs/exposure-control-development-results.md)。

M1-32 执行前暴露的 Decimal 成本基础精度缺陷已按明确授权登记为前置缺陷修复；
Accounting v1 语义、候选集合、选择规则与正式结果均未改变。原 Evaluation Artifact
保持逐字节不变，并通过追加式 provenance amendment 绑定实际执行的
`PortfolioAccounting` 源码哈希；该修正没有重复正式 Run、重写数据库研究记录或增加
逻辑 Observation。

M1-33 已正式封存 Hypothesis 3 `Exposure Control`：M1-32 的
Selected Candidate 保持 `NONE`，两个非零候选均被冻结，Exposure Control
Validation 为 `NOT_AUTHORIZED_NO_DEVELOPMENT_CANDIDATE`。随后从 M1-16
权威 Ledger 加载第四顺位 `Turnover Control`。Ledger 只定义了高层方向，未定义
唯一控制变量、受控对象、entry/exit/target 语义或 signal/execution 层边界，
因此 readiness 严格判定为 `NOT_READY`；未选择候选值、未执行真实研究、未访问
2027。详见
[Exposure Control Research Closure](docs/exposure-control-research-closure.md)
与 [Turnover Control Research Readiness](docs/turnover-control-research-readiness.md)。

M1-34 保留 M1-33 的 `NOT_READY` 为不可变历史，并通过
`M1-34_ARCHITECTURE_APPROVED_SEMANTIC_SUPPLEMENT` 定义 Turnover Control v1：
`turnover_hysteresis_band_bps` 是唯一变化维度，控制 SMA5 周围对称 hysteresis
band 的 raw regime transition eligibility。0 bps 必须逐 bar 复现原始 SMA5
regime；ON/OFF target 仍为 1/0，execution 保持不变。当前未选择任何非零
candidate、未创建 runtime、未执行真实研究，计算后的 readiness 为
`READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE`。详见
[Turnover Control Semantic Specification](docs/turnover-control-semantic-specification.md)
与
[Turnover Control Readiness Amendment](docs/turnover-control-readiness-amendment.md)。

M1-35 已冻结 Turnover Control Development Protocol：独立 runtime
`simple_trend_filter_turnover_hysteresis_target_percent@1.0.0` 只改变
`turnover_hysteresis_band_bps`，formal candidates 严格为 `{0, 25, 50}` bps。
Ledger 支持要求逐标的同时满足严格 turnover 降低与严格 execution-cost 降低，
且至少 2/3 标的支持；如果 25 与 50 都通过，必须选择较小结构变化 25，收益、
Sharpe、CAGR、回撤以及更低 turnover/cost 排名均不得覆盖该规则。当前仅为
`TURNOVER_CONTROL_DEVELOPMENT_RESERVED`，真实 Turnover Control Development
尚未执行。详见
[Turnover Control Development Protocol](docs/turnover-control-development-protocol.md)。

M1-36 已按冻结协议完成 Turnover Control Development：正式矩阵为
SPY、QQQ、IWM × `{0, 25, 50}` bps，另有三个 fully invested Benchmark，
并完成确定性 Replay。25 与 50 均在 3/3 标的上同时严格降低 turnover 与
execution cost；按预注册 smaller-change rule，Selected Candidate 为 `25` bps。
收益、Sharpe、CAGR、回撤、Benchmark 表现及 50 的更大 turnover/cost 降幅均未
覆盖该选择规则。Turnover Control Validation 仍为
`NOT_EXECUTED_FOR_TURNOVER_CONTROL`，不构成 Strategy Approval 或 PAPER/LIVE
授权。详见
[Turnover Control Development Results](docs/turnover-control-development-results.md)。

M1-37 已冻结 Turnover Control Validation Protocol：Validation candidate set
严格为 `{0, 25}`，其中 0 是固定 comparator，Development-selected 25 bps 是唯一
非零 candidate；Development 同样通过 3/3 的 Candidate 50 明确为
`NOT_AUTHORIZED_FOR_VALIDATION`，不得用于 rescue。Validation Snapshot 绑定
2018–2021 hypothesis-specific、multi-hypothesis-observed 数据。当前状态为
`VALIDATION_PROTOCOL_SEALED_UNOPENED`，authorization 尚未签发，Validation
Strategy/Benchmark runs 与 observation 均为 0。详见
[Turnover Control Validation Protocol](docs/turnover-control-validation-protocol.md)。

## 质量检查

运行测试：

```bash
uv run pytest
```

默认测试明确排除 `external` marker，因此不会访问市场数据 Provider。Live Provider
验证必须显式选择 `external` 且单独通过 Credential Gate。M1-10A 的 live Context
扩展由受限脚本单独执行。M1-10 正式实验及其默认回归完全离线，不需要
Provider 凭据；数据库密码只允许通过运行时环境变量提供。

运行 Ruff：

```bash
uv run ruff check .
```

运行 mypy：

```bash
uv run mypy
```

## 基础目录

- `quantos/`：QuantOS Python 包
- `quantos/core/`：少量系统级基础定义
- `quantos/config/`：统一的非敏感应用配置
- `quantos/logging/`：结构化日志初始化
- `quantos/db/`：异步 SQLAlchemy 基础设施与 PostgreSQL 健康检查
- `quantos/cache/`：异步 Redis 客户端与健康检查
- `quantos/data/`：provider-neutral 数据契约、内存 Provider 与质量验证代码
- `quantos/backtest/`：Snapshot-only 确定性回测、模拟成交与 Decimal 核算骨架
- `apps/api/`：最小 FastAPI 应用
- `tests/`：自动化测试
- `docs/`：项目文档
- `scripts/`：开发辅助脚本
- `config/`：非敏感配置模板
- `data/`：本地数据目录；数据文件默认不进入 Git

## 里程碑

```text
M0-01 ✅
M0-02 ✅
M0-03 ✅
M0-04 ✅
M0-05 ✅
M0-06 ✅
M0-07 ✅
M0-08 ✅
M0-09 ✅
M0-10 ✅
M0-11 ✅
M0-12 ✅
M0-13 ✅
M0-14 ✅
M0-15 ✅
M0-16 ✅
M0-17 ✅
M0-18 ✅
M0-19 ✅
M0-20 ✅
M0-21 ✅

M0 Foundation ✅
M1 Strategy Research ▶
M1-01 Baseline Research ✅
M1-02 Out-of-Sample Research Validation ✅
M1-03 Transaction Cost Robustness Stress ✅
M1-04 Walk-Forward Temporal Robustness ✅
M1-05 Parameter Sensitivity / Anti-Optimization ✅
M1-06 Real-Market Research Data Foundation ✅
M1-07 Live Real-Market Verification ✅
M1-08A/B Tiingo Multi-Year Real-Market Dataset ✅
M1-09 Corporate-Action Portfolio Accounting ✅
M1-10A Real-Market Warmup Context Snapshot Extension ✅
M1-10 First Governed Real-Market OOS Research ✅
M1-11 Portfolio Position Sizing ✅
M1-12 2025 Strict Holdout Research Protocol Pre-Registration ✅
M1-13 2025 Strict Holdout Dataset Acquisition / Qualification ✅
M1-14 2025 Strict Holdout Formal Execution ✅
M1-15 2025 Holdout Post-Mortem / Performance Attribution ✅
M1-16 Post-Holdout Research Hypotheses ✅
M1-17 Independent Research Dataset Foundation ✅
M1-18 Signal Persistence Development Protocol ✅
M1-19 Signal Persistence Development Execution ✅
M1-20 Signal Persistence Validation Protocol Freeze ✅
M1-21 Signal Persistence Validation Execution ✅
M1-22 Signal Persistence Evidence Synthesis & Strict-Holdout Readiness Review ✅
M1-23 Hypothesis 1 Closure & Holding Constraint Research Readiness Freeze ✅
M1-24 Holding Constraint Development Protocol Freeze ✅
M1-25 Holding Constraint Development Execution ✅
M1-26 Holding Constraint Validation Protocol Freeze ✅
M1-27 Holding Constraint Validation Execution ✅
M1-28 Holding Constraint Evidence Synthesis & Future-Holdout Readiness Review ✅
M1-29 Hypothesis 2 Closure & Exposure Control Research Readiness Freeze ✅
M1-30 Exposure Control Semantic Resolution & Readiness Amendment ✅
M1-31 Exposure Control Development Protocol Freeze ✅
M1-32 Exposure Control Preregistered Development Execution ✅
M1-33 Hypothesis 3 Closure & Hypothesis 4 Research Readiness Freeze ✅
M1-34 Turnover Control Semantic Resolution & Readiness Amendment ✅
M1-35 Turnover Control Development Protocol Freeze ✅
M1-36 Turnover Control Development Execution ✅
M1-37 Turnover Control Validation Protocol Freeze ✅
M1-38 Turnover Control Validation Execution ✅
M1-39 Turnover Control Evidence Synthesis & Research Decision ✅
M1-40 Turnover Control Closure & Hypothesis 5 Readiness ✅
M1-41 Economic Carry Semantic Resolution & Readiness Amendment ✅
M1-42 Economic Carry Development Protocol Freeze ✅
M1-43 Economic Carry Development Execution ✅
M1-44 Economic Carry Validation Protocol Freeze ✅
M1-45 Economic Carry Validation Execution ⛔ FAIL-CLOSED
M1-45R Economic Carry Validation Failure Recovery ✅
M1-46 Economic Carry Failed-Validation Evidence Synthesis & Closure ✅
M1-47 Research Program Synthesis & M1 Closure ✅
```

M1-38 的冻结结论为 `MECHANISM_CONFIRMED`（3/3 instruments）。这是特定假设下的
研究机制证据，不是 Strategy Approval，也不授权 PAPER 或 LIVE。

M1-39 已完成 Turnover Control 证据综合。Candidate 25 bps 在 Development 与
hypothesis-specific Validation 均获 3/3 支持，正式机制状态为
`MECHANISM_REPLICATED`。六组 Candidate 25 总回报均高于同组 Candidate 0，
但六组 fully invested Benchmark 总回报也均更高，因此经济状态为
`ECONOMICALLY_POSITIVE_VS_BASELINE_BUT_BENCHMARK_LAGGING`。Candidate 25 已冻结，
Candidate 50 不得 rescue；未来 2027 strict holdout 继续保持未获取、未观察并延后
预注册。详见
[Turnover Control Evidence Synthesis](docs/turnover-control-evidence-synthesis.md)。

M1-40 已正式关闭 Hypothesis 4，保持
`MECHANISM_REPLICATED_FUTURE_HOLDOUT_DEFERRED`，并冻结 Candidate 25、禁止
Candidate 50 rescue。权威 Ledger 第五项为 `Economic Carry`，但 Ledger 尚未定义
可执行的 holding-continuity 变量、控制层与状态转换，因此 readiness fail-closed 为
`NOT_READY`，未选择任何候选。下一步必须先完成 Hypothesis 5 Semantic Resolution
& Readiness Amendment，不能直接冻结 Development Protocol。详见
[Turnover Control Research Closure](docs/turnover-control-research-closure.md) 和
[Economic Carry Research Readiness](docs/economic-carry-research-readiness.md)。

M1-41 已通过 architecture-approved supplement 将 Economic Carry 定义为只作用于
exit 的 continuity grace，并保持 runtime 对 Corporate Action 完全盲。M1-40
`NOT_READY` 保留为不可变历史；追加式 readiness 现为
`READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE`。

M1-42 已冻结 Economic Carry Development Protocol：候选集严格为 `{0,1,2}`，
未来矩阵为 SPY、QQQ、IWM 各三个 grace candidate，共九个独立 Strategy runs，
且不新增正式 Benchmark run。正式 claim 只看 dividend entitlement event count 是否
严格高于 grace0 baseline；income、return 与其它经济指标不得覆盖。当前只新增一个
`TESTING` StrategyVersion，真实 Development、Validation 与 2027 访问均为零。详见
[Economic Carry Development Protocol](docs/economic-carry-development-protocol.md)。

M1-43 已按冻结协议完成一次正式 Development observation 与一次确定性 Replay。
Grace 1 和 Grace 2 均在 SPY、QQQ、IWM 获得 3/3 mechanism support；依据预注册的
smaller-change rule 选择 Grace 1。未发现实现或会计异常，Replay 完整通过；未访问
Validation 或 2027，也未新增 Benchmark。详见
[Economic Carry Development Results](docs/economic-carry-development-results.md)。

M1-44 已冻结 Economic Carry hypothesis-specific Validation Protocol。正式候选
严格为 grace 0 comparator 与 grace 1 selected candidate；grace 2 不获授权且不得
rescue。唯一 primary criterion 仍为 entitlement event count 严格增加，未来矩阵为
6 个 Strategy runs、0 个 Benchmark runs。Protocol 已 seal 但未签发 authorization，
本阶段未访问 Validation performance、未执行 accounting，也未触碰 2027。详见
[Economic Carry Validation Protocol](docs/economic-carry-validation-protocol.md)。

M1-45 在一次性 Authorization 签发并消费后，由于 Validation 执行审计错误地引用
Development accounting sequence，在 Evaluation 形成前 fail-closed。静态程序流审计
证明真实 Validation 数据已经产生 strategy path、Corporate Action accounting、
entitlement 与 performance objects，因此分类为
`RESULT_BEARING_VALIDATION_EXPOSURE_OCCURRED`。没有结果值输出或持久化，也没有形成
研究结论，但 2018–2021 已追加 `H5_FAILED_ATTEMPT_EXPOSED`，不得作为 clean H5
Validation 重试。M1-45R 保持科学 Protocol 不变，没有创建 Recovery Amendment 或
replacement Authorization。详见
[Economic Carry Validation Failure Recovery](docs/economic-carry-validation-failure-recovery.md)。

M1-46 已正式关闭当前 H5 研究周期。M1-43 的 Grace 1 Development evidence 保持
3/3 支持，但 M1-45 Validation 在 result-bearing exposure 后因工程错误失效，正式
Validation research conclusion 为 `NONE`。H5 总体状态冻结为
`DEVELOPMENT_SUPPORTED_VALIDATION_INVALIDATED`，2018–2021 不得 clean retry，
Grace 2 不得 rescue，2027 继续保持未获取、未观察。详见
[Economic Carry Failed-Validation Synthesis](docs/economic-carry-failed-validation-synthesis.md)
和 [Economic Carry Research Closure](docs/economic-carry-research-closure.md)。

M1-47 已从不可变 Artifact 综合 H1–H5，并将 M1 Research Program 冻结为
`M1_RESEARCH_PROGRAM_COMPLETE`。H1、H2、H4 仅获得未来 Strategy Assembly
consideration 资格；这不代表组合已经验证，也不构成 Strategy Approval。H3 保持
ineligible，H5 保持 research-only / Validation invalidated。2027 继续 untouched。
M1 Engineering Final Closure 尚有一步。详见
[M1 Research Program Synthesis](docs/m1-research-program-synthesis.md) 和
[M1 Research Program Closure](docs/m1-research-program-closure.md)。

M1-48 已完成非行为型工程清债，并将研究、工程与整体状态分别冻结为
`M1_RESEARCH_PROGRAM_COMPLETE`、`M1_ENGINEERING_COMPLETE` 与 `M1_COMPLETE`。
M2 交接状态为 `READY_FOR_M2_STRATEGY_ASSEMBLY`：默认仅可考虑 H1、H2、H4；
H3 排除，H5 保持 research-only。独立机制验证不代表组合验证，2027 仍受保护，
15% 年化收益目标仅为 aspirational。详见
[M1 Final Engineering Closure](docs/m1-final-engineering-closure.md) 和
[M1 to M2 Handoff](docs/m1-to-m2-handoff.md)。

M2 已开始：`M2 STARTED`。

M2-01 通过纯静态语义与 synthetic tests 选择并冻结
`H4_THEN_H1_THEN_H2`。H4 负责价格距离滞回，H1 确认 H4 regime request，H2
只控制已确认退出的持有资格；被 H2 阻挡的退出请求必须可锁存且可由重新确认的 ON
取消。当前 `NO ASSEMBLED STRATEGY EVALUATED`，没有 Backtest、Replay、Provider、
Snapshot 或性能访问。详见
[Strategy Assembly Architecture](docs/m2-strategy-assembly-architecture.md) 和
[Strategy Interaction Semantics](docs/m2-strategy-interaction-semantics.md)。

M2-02 已冻结第一轮 C0–C4 assembly experiment、deterministic configuration
identity、Q1–Q4 interaction questions、完整性优先的候选选择规则，以及 no-grid / no-rescue
边界。H4 是第一轮 anchor；H3/H5 排除。未来执行矩阵为 SPY/QQQ/IWM × C0–C4，
但本阶段状态仅为 `M2-02 PREREGISTERED`：
`NO ASSEMBLY BACKTEST EXECUTED`。2018–2021 仅绑定 identity，2027 继续 untouched。
详见 [Strategy Assembly Development Protocol](docs/m2-strategy-assembly-development-protocol.md)。

M2-03 在正式执行前发现 redundancy warning 只有名称、没有可计算规则，因此以
`BLOCKED_PRE_EXECUTION_NO_RESULT_EXPOSURE` 停止。没有创建 runtime、StrategyVersion、
Backtest、Metrics 或 Assembly Development observation。

M2-04 通过 append-only Amendment 将四个 warning 的公式、边界、阈值、aggregation
和 integrity priority 冻结为 `REDUNDANCY_RULE_PREREGISTERED`。原 M2-02 Protocol
保持不变；未来执行必须同时绑定 Original Protocol、Amendment 与 Effective Protocol。
详见 [Strategy Assembly Redundancy Amendment](docs/m2-strategy-assembly-redundancy-amendment.md)。

M2-05 Strategy Assembly Development Execution 在真实 Development 状态路径完成后发生 `TypeError`，以 `FAIL-CLOSED` 停止。现有证据不能证明 execution、result、metrics 与 economic values 是否形成，因此 M2-05R 保守分类为 `ASSEMBLY_DEVELOPMENT_EXPOSURE_UNCERTAIN`；不存在 Assembly candidate result、Evaluation 或 Replay，不允许在相同 Development dataset 上 clean retry。既有 StrategyVersion 保持 `TESTING` 并登记为 failed-attempt provenance。详见 [Strategy Assembly Development Failure Recovery](docs/m2-strategy-assembly-development-failure-recovery.md)。

M2-06 已将 Assembly Development Cycle 1 正式冻结为 `CLOSED_WITHOUT_VALID_EMPIRICAL_SELECTION`。Assembly Research 等待新的事前注册证据机会；Assembly Engineering `CONTINUES`。C4 仅为 `ENGINEERING_REFERENCE_ONLY`，用于最大 integration surface 覆盖，不构成研究选择、验证、Approval 或交易资格。详见 [Assembly Development Failure Synthesis](docs/m2-assembly-development-failure-synthesis.md) 和 [Assembly New Research Design](docs/m2-assembly-new-research-design.md)。

M2-07 已将 Decimal target sequence 的 JSON 序列化缺陷定位为与 M2-05
失败一致的非语义工程根因，并以独立 patch provenance 完成修复。C0-C4 的
synthetic equivalence、状态机边界、脱敏异常捕获、单调 exposure ledger、
per-run 原子性与 Artifact 完整性均已加固；M2 Research Cycle 1 仍关闭，
Assembly Engineering 状态为 `ASSEMBLY_RUNTIME_ENGINEERING_HARDENED`，C4 仍为
`ENGINEERING_REFERENCE_ONLY`。本阶段没有正式 Backtest、真实数据访问、Provider、
Selection、Approval 或 2027 访问。详见
[Assembly Runtime Engineering Repair](docs/m2-assembly-runtime-engineering-repair.md) 和
[Assembly Runtime Hardening](docs/m2-assembly-runtime-hardening.md)。

## M2 Engineering Closure 与 M3 交接

M2-08 保持 `M2_ASSEMBLY_RESEARCH_CYCLE_1_CLOSED`，并将 Engineering 冻结为
`M2_ASSEMBLY_ENGINEERING_COMPLETE`。当前没有经验选中的 Assembly candidate；
`simple_trend_filter_assembled_target_percent@1.0.0` 仅为
`ENGINEERING_REFERENCE_RUNTIME`，C4 仍为 `ENGINEERING_REFERENCE_ONLY`。

Strategy 必须终止于 `OrderIntent`，RiskEngine 在 `OrderIntent` 与
ExecutionEngine 之间不可绕过。M3 Portfolio/Risk 可在不依赖任何已验证策略的前提下
开发，当前状态为 `READY_FOR_M3_PORTFOLIO_RISK_ENGINEERING`，不代表 Strategy
Approval、PAPER、LIVE 或 Broker 就绪。详见
[M2 Assembly Engineering Closure](docs/m2-assembly-engineering-closure.md) 和
[M2 to M3 Portfolio/Risk Handoff](docs/m2-to-m3-portfolio-risk-handoff.md)。

## M3-01 Portfolio/Risk Foundation

M3-01 已建立 `PortfolioService`、纯 `Decimal` 组合估值、`RiskPolicy`、
`RiskContext`、有序 `RiskRule`、意图归一化、`RiskEngine`、幂等身份和审计模型。
固定执行边界为 `Strategy -> Signal/State -> OrderIntent -> RiskEngine ->
RiskDecision -> ExecutionEngine -> BrokerAdapter`，RiskEngine 不可绕过。

当前冻结的策略仅为 `TESTING`，其中 long-only、cash-only、no-leverage 和
no-short 是当前策略约束，而非领域模型的永久限制。机器 `PASS` 不等于人工批准、
策略批准或纸面/实盘授权。本阶段未创建生产订单、交易、Broker 动作、Provider
调用、数据库迁移或 2027 访问。

详细设计见 [Portfolio/Risk Architecture](docs/m3-portfolio-risk-architecture.md)、
[Risk Policy Foundation](docs/m3-risk-policy-foundation.md) 和
[Risk Audit and Idempotency](docs/m3-risk-audit-and-idempotency.md)。

## M3-02 Portfolio Valuation Engine

M3-02 已建立 supplied approved marks 驱动的确定性 Portfolio valuation：复用
现有 `Position` / `PortfolioSnapshot`，以 Decimal 计算 equity、NAV、PnL、
gross/net exposure、signed/absolute weights，并保留 LONG/SHORT/NET 语义。

当前仅有 USD single-currency TESTING policy；缺失或未来 mark、多币种但无 FX、
重复持仓与无效状态都会失败安全。Portfolio state 是 QuantOS 内部可信状态，
不等于未来 Broker truth。本阶段没有 migration、Provider、交易副作用或 2027 访问。

详见 [Portfolio State and Valuation](docs/m3-portfolio-state-and-valuation.md) 和
[Portfolio Valuation Policy](docs/m3-portfolio-valuation-policy.md)。

## M3-03 Portfolio Trade Accounting

M3-03 已建立确定性的 `Trade -> PortfolioAccountingEngine -> accounting state`
状态迁移。系统复用现有 `Trade`、`Position` 和 `PortfolioSnapshot`，以纯
`Decimal` 实现现金、signed position、average cost、realized PnL、commission、
cross-zero、强幂等和有序 replay，并通过 application context 补齐 instrument
identity。

Accounting 与 valuation 严格分离：交易只更新现金、数量和成本基础；最终
unrealized PnL、equity、NAV 和 exposure 由 M3-02 使用 approved marks 计算。
当前 TESTING policy 为 USD cash-only；SHORT/NET 仍保留通用会计能力。本阶段没有
Broker、Provider、EventBus 发布、数据库迁移、生产交易或 2027 访问。

详见 [Portfolio Trade Accounting](docs/m3-portfolio-trade-accounting.md) 和
[Portfolio State Transition](docs/m3-portfolio-state-transition.md)。

## M3-04 Core Risk Engine

M3-04 binds M3-03 accounting state and M3-02 valuation/approved marks into an
immutable RiskContext. It deterministically normalizes TARGET_PERCENT,
TARGET_POSITION, and QUANTITY and produces Decimal projected risk facts.

The versioned TESTING RiskPolicy orders structural, long-only/no-short,
cash-only/no-leverage, kill-switch, idempotency, and stale-intent rules.
Authority mismatches and rule exceptions fail safe.

The persistence scope is an interface plus an in-memory contract fake, not a
durable audit ledger; migration is `NONE`. Machine PASS is not human, PAPER,
LIVE, Broker, or Execution authorization. See
[Risk Context Integration](docs/m3-risk-context-integration.md),
[Core Risk Rule Engine](docs/m3-core-risk-rule-engine.md), and
[Risk Audit Persistence Boundary](docs/m3-risk-audit-persistence-boundary.md).

## M3-05 Versioned Risk Limit Framework

M3-05 adds immutable `RiskLimit`, ordered `RiskLimitSet`, append-only policy
amendments, deterministic effective-policy identity, field-level policy diff, and
rules for target percent, position weight, gross/net exposure, and order/position
notional. Every rule consumes the canonical M3-04 projected facts and records its
exact limit provenance.

`MODIFY` is allowed only for a uniquely determined target-percent cap. The
original intent is retained, the proposal uses the exact configured cap, and the
modified intent receives one canonical rebuild plus one hard-rule/limit
revalidation. Hard `REJECT` always wins. Current values are TESTING-only synthetic
fixtures: `PRODUCTION_RISK_LIMIT_VALUES_DEFINED = NO`.

This framework stops at `RiskDecision`; it creates no production order intent,
order, trade, approval, PAPER/LIVE action, Broker or Provider call, database
migration, or 2027 access. See
[Versioned Risk Limits](docs/m3-versioned-risk-limits.md) and
[Risk Policy Versioning](docs/m3-risk-policy-versioning.md).

## M3-06 Risk Authorization Ledger

M3-06 persists `VersionedRiskEvaluation`, `VersionedRiskAuditRecord`, and
immutable `RiskAuthorizationRecord` facts as one atomic PostgreSQL bundle.
PASS and successfully revalidated MODIFY decisions can become machine-risk
eligible; REJECT decisions remain durably explainable but not authorized.
Exact retries are idempotent, restart recovery does not rerun RiskEngine, and
row-locked append-only events provide single-use consumption and typed revocation
foundations.

This ledger does not invoke ExecutionEngine and grants no human, PAPER, or LIVE
authorization. It defines no production TTL or risk thresholds, creates no
production Order or Trade, calls no Broker or Provider, and does not access 2027.
See [Risk Authorization Ledger](docs/m3-risk-authorization-ledger.md),
[Risk Audit Persistence](docs/m3-risk-audit-persistence.md), and
[Execution Eligibility Boundary](docs/m3-execution-eligibility-boundary.md).

## M3-07 Portfolio/Risk Recovery

M3-07 adds the minimal durable accounting recovery boundary that was absent from
M3-03: complete immutable accounting states plus exact replayable transition
inputs. Process/repository restart recovers PostgreSQL facts, validates their
identity, and deterministically replays the same state. The M3-06 risk ledger
remains the durable authorization authority; caches and Redis never outrank it.

Typed reconciliation detects accounting, valuation, effective-policy, and
operational-state staleness without rerunning RiskRules or rewriting history.
Uncertainty, corruption, dependency outage, and replay divergence block future
execution handoff eligibility. Health remains separate from readiness, and
degraded read-only audit never implies execution readiness.

The deterministic engineering-only fault registry contains 15 named faults and
25 synthetic scenarios. M3-07 still performs no Broker or Provider call, creates
no production OrderIntent/RiskDecision/Order/Trade, grants no PAPER/LIVE or human
approval, and leaves 2027 untouched. See
[Portfolio/Risk Recovery](docs/m3-portfolio-risk-recovery.md),
[Portfolio/Risk Reconciliation](docs/m3-portfolio-risk-reconciliation.md),
[Failure Injection](docs/m3-failure-injection.md), and
[Recovery Readiness](docs/m3-recovery-readiness.md).

## M3-08 Portfolio/Risk Engineering Closure and M4 Handoff

M3 Portfolio/Risk engineering is formally complete. The frozen chain ends at a
durable, audit-linked, currently eligible `RiskAuthorizationRecord`; an in-memory
PASS or cache entry is never execution authority. The deterministic
`ExecutionAuthorizationEnvelope` defines the only legal future ExecutionEngine
input while creating no execution-side fact.

M4 is ready for engineering, not operation. Its frozen requirements include an
immediate authority recheck, single-use authorization consumption, a safe atomic
consumption-plus-execution-fact boundary, core `Order`/`Trade` reuse, explicit
execution idempotency, and recovery for submission failures and acknowledgement
loss. Current execution environment is `DISABLED`; no Broker is selected, and no
human, PAPER, or LIVE authorization is granted.

See [M3 Engineering Closure](docs/m3-engineering-closure.md),
[M3 to M4 Execution Handoff](docs/m3-to-m4-execution-handoff.md), and
[M3 Execution Boundary](docs/m3-execution-boundary.md).

## M4-01 Execution Foundation

M4-01 establishes deterministic `ExecutionRequest`, `ExecutionAttempt`, and
execution audit facts. Execution starts only from the durable M3-08
`ExecutionAuthorizationEnvelope`; current risk authority, recovery readiness,
and ledger availability are checked again before consumption.

The authorization `CONSUMED` event, first execution attempt, and audit record
commit in one PostgreSQL transaction. Exact retry and post-commit
acknowledgement-loss recovery return the existing semantic attempt. Concurrent
callers have one winner, and inconsistent durable states fail closed.

Execution remains `DISABLED` by default. Explicit `TESTING` + `SIMULATION` is
engineering-only and creates no production Order or Trade. OrderFactory is a
disabled pure contract and BrokerAdapter has no implementation. PAPER/LIVE and
all broker networking require separate governance.

See [M4 Execution Architecture](docs/m4-execution-architecture.md),
[M4 Authorization Consumption](docs/m4-authorization-consumption.md), and
[M4 Execution Failure Model](docs/m4-execution-failure-model.md).

本项目不承诺或宣传任何投资收益。

## M4-04 Fill & Trade Foundation

QuantOS now has a SIMULATION-only, broker-neutral fill-to-core-Trade boundary with strong fill identity, partial/full fill lifecycle updates, one-fill/one-Trade traceability, and one atomic PostgreSQL economic unit that reuses M3-03 portfolio accounting. See `docs/m4-broker-fill-events.md`, `docs/m4-fill-to-trade.md`, and `docs/m4-trade-traceability.md`. Real broker fills, production Trades, PAPER, and LIVE remain out of scope.

## M4-03 Broker-Neutral Submission Foundation

QuantOS now has a SIMULATION-only broker-neutral submission boundary with a deterministic fake broker, durable pre-send intent, stable client order IDs, typed ambiguity, and reconciliation. See `docs/m4-broker-adapter.md`, `docs/m4-order-submission.md`, and `docs/m4-submission-reconciliation.md`. This is infrastructure only: there is no real broker, PAPER/LIVE connectivity, fill handling, or Trade creation.

## M4-02 Order Factory & Lifecycle

M4-02 reuses the core `Order` and converts only a durable, consumed,
`READY_FOR_ORDER_CREATION` execution attempt through an exact, deterministic
OrderFactory. The existing `orders` table is the current snapshot; durable
execution-order linkage and append-only lifecycle events provide restart,
idempotency, and replay integrity.

Lifecycle transitions use cumulative filled quantity and an explicit legal
matrix. M4-02 remains TESTING/SIMULATION only: it makes no Broker call, creates
no Trade or accounting effect, and does not authorize PAPER or LIVE.

See [Order Factory](docs/m4-order-factory.md),
[Order Lifecycle](docs/m4-order-lifecycle.md), and
[Order Traceability](docs/m4-order-traceability.md).

## M4-05 Cancellation & Reconciliation Foundation

QuantOS now has a SIMULATION-only, broker-neutral cancellation boundary with deterministic cancel identity, durable pre-send state, typed acknowledgement-loss ambiguity, and append-only broker/local reconciliation. Cancel rejection remains distinct from Order rejection; missing broker fill facts are never fabricated, and partial fills survive cancellation. The cancel/fill effective-boundary policy is defined while real-broker semantics remain unvalidated.

See [Order Cancellation](docs/m4-order-cancellation.md), [Cancel/Fill Race](docs/m4-cancel-fill-race.md), and [Broker Reconciliation](docs/m4-broker-reconciliation.md). This milestone adds no real broker, production Trade, PAPER/LIVE connectivity, Provider access, or 2027 access.

## M4-06 Execution Recovery & Paper Readiness

QuantOS now has an execution-wide, analysis-first recovery coordinator, immutable chain snapshots and plans, cross-layer integrity and local replay checks, deterministic failure injection, and an append-only recovery audit. PostgreSQL durable facts outrank reconciliation facts, reconstructed runtime state, and cache. Ambiguous broker side effects require reconciliation and are never blindly retried.

The engineering handoff is `READY_FOR_PAPER_BROKER_ENGINEERING`, not PAPER enablement. `PAPER_ENABLED = NO`, `LIVE_ENABLED = NO`, and real-broker readiness remains `NOT_EVALUATED`. A future paper adapter must use the same RiskAuthorization, ExecutionEngine, Order, and BrokerAdapter boundaries; it cannot use backtest shortcuts.

See [Execution Recovery](docs/m4-execution-recovery.md), [End-to-End Failure Injection](docs/m4-end-to-end-failure-injection.md), [Paper-Broker Readiness](docs/m4-paper-broker-readiness.md), and [Execution Traceability](docs/m4-execution-traceability.md).

## M4-07 Execution Engineering Closure & Paper-Broker Handoff

M4 Execution Engineering is complete with state `M4_EXECUTION_ENGINEERING_COMPLETE` and handoff `READY_FOR_M5_PAPER_TRADING_ENGINEERING`. The complete RiskAuthorization-to-recovery execution chain is frozen as broker-neutral authority for the future paper layer.

This handoff does not activate trading. `PAPER_ENABLED = NO`, `LIVE_ENABLED = NO`, real-broker integration is not started, and no broker credentials are present. Future paper support must reuse RiskAuthorization, ExecutionEngine, core Order/Trade, lifecycle, accounting, cancellation, reconciliation, and recovery; it may differ only at the broker adapter and explicit versioned simulation-model boundaries.

See [M4 Engineering Closure](docs/m4-engineering-closure.md), [M4 to M5 Paper Handoff](docs/m4-to-m5-paper-handoff.md), [Paper Enablement Governance](docs/m4-paper-enablement-governance.md), and [Real-Broker Gaps](docs/m4-real-broker-gaps.md).

## M5-01 Paper Broker Architecture & Deterministic Simulation Foundation

QuantOS now has a SIMULATION-only, deterministic PaperBrokerAdapter foundation that reuses the M4 BrokerAdapter, core Order, BrokerFillEvent, core Trade, PortfolioAccounting, cancellation, and reconciliation boundaries. It includes immutable Paper venue/account/policy/scenario identities, explicit synthetic market context, deterministic fill/latency/commission fixtures, and auditable model provenance.

This is engineering infrastructure, not trading activation. `PAPER_ENABLED = NO`, `LIVE_ENABLED = NO`, no real broker is connected, no credentials exist, and no research or 2027 data is accessed. The initial models are synthetic fixtures and do not claim realistic execution economics.

See [Paper Broker Architecture](docs/m5-paper-broker-architecture.md), [Paper Execution Policy](docs/m5-paper-execution-policy.md), [Deterministic Simulation Foundation](docs/m5-paper-simulation-foundation.md), and [Paper Provenance](docs/m5-paper-provenance.md).


## M5-02 Paper Execution Models

QuantOS now has an explicit, versioned Paper market-data authority and deterministic Fill V2, slippage, latency, and commission model composition. Quote, bar, and reference-price contexts are immutable; freshness, future-context, sequence, no-lookahead, quantity, time-ordering, and LIMIT-price protections fail closed. Model and context hashes flow into auditable per-fill economic provenance while M4 remains the sole Trade and portfolio-accounting authority.

This is engineering simulation only. `PAPER_ENABLED = NO`, `LIVE_ENABLED = NO`, there is no provider or real-broker call, and the synthetic models make no execution-realism claim.

See [Paper Market Data Authority](docs/m5-paper-market-data-authority.md), [Paper Fill Models](docs/m5-paper-fill-models.md), [Paper Latency, Slippage, and Commission](docs/m5-paper-latency-slippage-commission.md), and [Paper Model Provenance](docs/m5-paper-model-provenance.md).


## M5-03 Durable Paper Venue

QuantOS now has a durable simulated venue boundary with deterministic PaperVenueSession identity, venue-side Order/Fill facts, an append-only event ledger, restart recovery, deterministic replay, local↔venue reconciliation, and integrity/readiness evaluation. The durable adapter uses the existing broker-neutral M4 submission and fill contracts; venue persistence and local economic persistence remain logically separate.

This is a restart-safe engineering foundation only. `PAPER_ENABLED = NO`, `LIVE_ENABLED = NO`, and there are no real-broker, Provider, research, credential, or 2027 side effects.

See [Paper Venue State](docs/m5-paper-venue-state.md), [Paper Session](docs/m5-paper-session.md), [Paper Venue Recovery](docs/m5-paper-venue-recovery.md), and [Paper/Local Reconciliation](docs/m5-paper-local-reconciliation.md).


## M5-04 Paper Orderbook & Session Control

QuantOS now has an explicit Paper market-session lifecycle, append-only session events, deterministic price-time engineering priority, a restart-safe orderbook projection, context-bound matching evaluations, and idempotent DAY/GTC close handling. The orderbook is derived from durable venue facts and is not a second economic truth.

This is a deterministic engineering orderbook, not real exchange microstructure. It makes no claims about queue position, hidden liquidity, market impact, routing, or auctions. `PAPER_ENABLED = NO` and `LIVE_ENABLED = NO`.

See [Paper Market Session](docs/m5-paper-market-session.md), [Paper Orderbook](docs/m5-paper-orderbook.md), [Paper Venue Lifecycle](docs/m5-paper-venue-lifecycle.md), and [Paper Time-in-Force](docs/m5-paper-time-in-force.md).


## M5-05 Paper Runtime Orchestration

QuantOS now has an engineering-only Paper runtime coordinator, explicit deterministic clock, safety-first durable event loop, restart/resume inspection, runtime readiness, and an end-to-end synthetic session runner. The runtime routes work through existing M4/M5 services and never becomes Order, Fill, Trade, or Accounting authority.

Runtime pause and stop are distinct from broker cancellation and market close. Replay verifies durable history without repeating economic side effects. `PAPER_ENABLED = NO`, `LIVE_ENABLED = NO`, and there are no real-broker, Provider, research, credential, or 2027 side effects.

See [Paper Runtime](docs/m5-paper-runtime.md), [Paper Event Loop](docs/m5-paper-event-loop.md), [Paper Session Runner](docs/m5-paper-session-runner.md), and [Paper Runtime Recovery](docs/m5-paper-runtime-recovery.md).


## M5-06 Paper Operational Readiness

QuantOS now has a deterministic operational-readiness aggregator, immutable Paper governance model, typed operator controls, executable startup/shutdown checklists, incident-safe emergency-stop plan, and activation dry run. Health, technical readiness, and activation authorization remain distinct. Existing Risk, Execution, Venue, Session, Runtime, Recovery, Reconciliation, and kill-switch authorities are aggregated rather than reimplemented.

Technical readiness does not authorize operation. Explicit versioned human approval bound to exact account, venue, policy, model, market-data, and runtime authorities is required. M5-06 performs no activation: `PAPER_ACTIVATION_AUTHORIZED = NO`, `PAPER_ENABLED = NO`, and `LIVE_ENABLED = NO`.

See [Paper Operational Readiness](docs/m5-paper-operational-readiness.md), [Paper Activation Governance](docs/m5-paper-activation-governance.md), [Startup and Shutdown Runbook](docs/m5-paper-startup-shutdown-runbook.md), [Operator Controls](docs/m5-paper-operator-controls.md), and [Incident Response](docs/m5-paper-incident-response.md).


## M5-07 Paper Engineering Closure

M5 Paper engineering is formally complete and frozen as `M5_PAPER_ENGINEERING_COMPLETE`, with handoff `READY_FOR_PAPER_ACTIVATION_MILESTONE`. The broker-neutral Risk → Execution → internal durable Paper Venue → Runtime → Trade/Accounting → Operational Readiness → Governance chain is closed without introducing a second trading stack.

Closure is not activation. The operational market feed is not configured, activation blockers remain explicit, and `PAPER_ACTIVATION_AUTHORIZED = NO`, `PAPER_ENABLED = NO`, and `LIVE_ENABLED = NO`. The next milestone may review and remediate prerequisites only after separate authorization.

See [M5 Engineering Closure](docs/m5-engineering-closure.md), [Paper Activation Handoff](docs/m5-paper-activation-handoff.md), [Activation Blockers](docs/m5-paper-activation-blockers.md), [Activation Scope](docs/m5-paper-activation-scope.md), and [Traceability Closure](docs/m5-paper-traceability-closure.md).


## M6-02 Operational Paper Feed and Instrument Scope

Provider-neutral feed and explicit durable instrument-scope engineering are
implemented; no real Provider or formal instrument universe is configured.
PAPER activation authorization, PAPER and LIVE remain disabled.

See [Operational Feed](docs/m6-paper-operational-market-feed.md),
[Recovery](docs/m6-paper-feed-recovery.md),
[Allowlist](docs/m6-paper-instrument-allowlist.md), and
[Readiness](docs/m6-paper-feed-scope-readiness.md).

## M6-01 Paper Activation Prerequisite Remediation

QuantOS now has a fail-closed Paper activation prerequisite layer: row-locked
kill-switch revocation reuses the existing RiskAuthorization ledger, governance
approvals use immutable records plus append-only events, activation authority is
durable but cannot become ACTIVE, and feed/allowlist readiness is explicit. A
structured Preflight and Dry Run report precise remaining blockers without
enabling operation.

This milestone performs no activation. The operational feed, instrument
allowlist, human approval, activation authority, and Paper environment remain
unconfigured or disabled. `PAPER_ACTIVATION_AUTHORIZED = NO`,
`PAPER_ENABLED = NO`, and `LIVE_ENABLED = NO`.

See [Paper Activation Prerequisites](docs/m6-paper-activation-prerequisites.md),
[Kill-Switch Revocation](docs/m6-kill-switch-revocation.md),
[Paper Governance Persistence](docs/m6-paper-governance-persistence.md),
[Paper Market Feed Authority](docs/m6-paper-market-feed-authority.md), and
[Paper Activation Remediation](docs/m6-paper-activation-remediation.md).


## M6-03 CN/US Operational Feed Integration

QuantOS now has a provider-neutral A-share QMT/MiniQMT/XtData gateway contract, a market-data-only Alpaca adapter, durable provider/Instrument mappings, explicit CN/US market-rule authorities, and conservative per-market readiness. The current implementation is an engineering foundation: the QMT Windows environment and Alpaca credentials are not configured, real-provider smokes were not run, and the formal activation allowlist remains absent.

`PAPER_ACTIVATION_AUTHORIZED = NO`, `PAPER_ENABLED = NO`, and `LIVE_ENABLED = NO`. No external Paper broker or real broker is enabled.

See [QMT Gateway](docs/m6-qmt-market-data-gateway.md), [Alpaca Adapter](docs/m6-alpaca-market-data-adapter.md), [Provider Mapping](docs/m6-provider-instrument-mapping.md), [CN/US Rules](docs/m6-cn-us-market-rules.md), and [Dual-Market Readiness](docs/m6-dual-market-feed-readiness.md).

## M6-04 Dual-Market Operational Configuration and Formal Scope

QuantOS now has a durable, immutable, non-secret dual-market operational
configuration and a formal non-test candidate scope for CN 510300/159915 and US
SPY/QQQ. Candidate provider mappings and CN/US rule bindings remain fail-closed
until canonical metadata, official rule sources, local runtime configuration,
and actual sanitized provider evidence are available.

The current process has neither complete QMT nor complete Alpaca configuration,
so both real-provider smokes are recorded as `NOT_RUN_CONFIGURATION_MISSING`
with zero provider and trading calls. Scope configuration is not governance:
`PAPER_ACTIVATION_AUTHORIZED = NO`, `PAPER_ENABLED = NO`, and
`LIVE_ENABLED = NO`.

See [Operational Configuration](docs/m6-dual-market-operational-configuration.md),
[Formal Scope](docs/m6-formal-paper-instrument-scope.md),
[QMT Validation](docs/m6-qmt-operational-validation.md),
[Alpaca Validation](docs/m6-alpaca-operational-validation.md), and
[Configuration Readiness](docs/m6-dual-market-configuration-readiness.md).

## M6-05 Runtime Configuration and Real Provider Validation

QuantOS now has explicit non-secret QMT and Alpaca runtime-configuration
contracts, sanitized Provider-validation evidence, per-instrument metadata and
rule-source evidence, four independent readiness records, and fail-closed
Activation Preflight/Dry Run V6.

The current task process has neither complete QMT nor complete Alpaca
configuration. Both real smokes are therefore recorded as
`NOT_RUN_CONFIGURATION_MISSING`, Provider and Trading API call counts remain
zero, all mappings/rules/instruments remain pending, and no Instrument Master
record is mutated. M6-05 reuses the 0022 validation-audit persistence and adds
no migration.

`PAPER_ACTIVATION_AUTHORIZED = NO`, `PAPER_ENABLED = NO`, and
`LIVE_ENABLED = NO`.

See [Runtime Configuration](docs/m6-runtime-provider-configuration.md),
[QMT Runtime Validation](docs/m6-qmt-runtime-validation.md),
[Alpaca Runtime Validation](docs/m6-alpaca-runtime-validation.md),
[Instrument Metadata Validation](docs/m6-instrument-metadata-validation.md), and
[Market Rule Source Validation](docs/m6-market-rule-source-validation.md).

## M6-06 Local Provider Runtime Setup and Read-Only Smoke

QuantOS now provides an offline-by-default provider doctor, an explicit read-only Alpaca market-data smoke boundary, a Mac-to-Windows QMT gateway contract validator, and a Windows XtData-only gateway bootstrap under `tools/qmt_gateway`. Run configuration inspection with:

```bash
.venv/bin/python -m quantos provider doctor --provider all
```

Network validation occurs only when `--smoke` is supplied. Current local QMT and Alpaca configuration remains incomplete, so no real Provider network call was made. Formal mappings, metadata, official rule evidence, and activation authority remain pending. `PAPER_ACTIVATION_AUTHORIZED = NO`, `PAPER_ENABLED = NO`, and `LIVE_ENABLED = NO`.

See [Local Provider Setup](docs/m6-local-provider-setup.md), [Alpaca Local Setup](docs/m6-alpaca-local-setup.md), [Provider User Checklist](docs/m6-provider-user-checklist.md), and [Windows QMT Gateway](tools/qmt_gateway/README.md).
