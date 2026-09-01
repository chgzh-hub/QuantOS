# QuantOS Core Persistence

M0-08 为核心领域对象建立最小 PostgreSQL 持久化边界。当前只负责 ORM 映射、Repository、migration 和 CRUD，不包含策略、风控或交易执行逻辑。

## Domain 与 ORM 分离

- 不可变 Pydantic 领域模型继续位于 `quantos/core/models/`。
- SQLAlchemy ORM 位于 `quantos/persistence/models/`。
- ORM 不继承领域模型，领域模型也不依赖 SQLAlchemy。
- `quantos/persistence/mappers/` 显式完成 Domain 与 ORM 的双向转换。
- UUID、Decimal、Enum 和 timezone-aware datetime 在边界上保持类型与语义。

## Repository pattern

async Repository 接口位于 `quantos/persistence/repositories/interfaces.py`，PostgreSQL SQLAlchemy 实现位于 `quantos/persistence/repositories/postgres.py`。

每个 Repository 方法创建短生命周期 AsyncSession；一次操作构成一个事务，成功 commit，异常 rollback。查询单个不存在对象时统一返回 `None`；唯一约束冲突转换为 `DuplicateEntityError`，其他数据库错误转换为不含 DSN 或 SQL 参数的 `RepositoryError`。

业务层和未来 Service 只依赖 Repository 接口，不接触 AsyncSession。当前没有全局 Session、长生命周期 Session、Active Record 或复杂 Unit of Work。

## 当前表

- `instruments`
- `signals`
- `order_intents`
- `risk_decisions`
- `orders`
- `trades`
- `positions`
- `portfolio_snapshots`

金融精确字段使用 `NUMERIC(38, 18)`，业务时间使用 `TIMESTAMP WITH TIME ZONE`，业务 UUID 直接作为主要标识。

`positions` 只表示一个 portfolio 下按 symbol 和 position_side 区分的最新持仓状态。`portfolio_snapshots` 只保存组合汇总值；positions 不作为 JSON 存入快照表。

## 当前明确不做

- Bar、Tick 或大规模 market data PostgreSQL 表
- EventBus persistence、event store 或 event sourcing
- Redis 业务缓存、Pub/Sub、Streams 或分布式锁
- Strategy、RiskEngine、Execution 或 Broker
- 业务 HTTP CRUD API

## 测试隔离

Repository 集成测试在本地 PostgreSQL 中创建随机命名的临时测试数据库，通过 ORM metadata 创建测试表。测试结束后强制关闭连接并只删除该临时数据库，不写入长期开发数据库，也不删除 Docker volume。

Alembic migration 则在空的本地开发业务表上单独验证 upgrade、downgrade 到 `0001_initial_infrastructure`，再 upgrade 到当前 head。
