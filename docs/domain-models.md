# QuantOS Core Domain Models

M0-06 为 QuantOS 建立统一业务语言。这里的模型是不可变、可验证、可序列化的数据结构，不是数据库表，也不包含策略、风控或交易执行逻辑。

## 未来数据关系

```text
Market Data (Bar / Tick)
    ↓
Strategy
    ↓
Signal
    ↓
OrderIntent
    ↓
RiskDecision
    ↓
Order
    ↓
Trade
    ↓
Position
    ↓
PortfolioSnapshot
```

- Instrument 描述证券或其他资产的静态身份信息；枚举中出现某种资产不代表系统已经支持交易该资产。
- Bar 与 Tick 表达带时区的市场数据事实，不负责下载、订阅或聚合。
- Signal 只表达策略信号，不负责下单。
- OrderIntent 使用 QUANTITY、TARGET_POSITION 或 TARGET_PERCENT 三种互斥语义，等待未来 RiskEngine 审核。
- RiskDecision 只记录 PASS、MODIFY 或 REJECT 结果；M0-06 没有实现 RiskEngine。
- Order 与 Trade 分别表示订单状态事实和已成交事实，不包含路由、撮合、提交或自动更新逻辑。
- Position 与 PortfolioSnapshot 是已经计算好的状态快照，不负责盈亏计算、现金流水或资产估值。

## Event

Event 是上述模块之间未来统一传递信息的数据包，包含事件 UUID、事件类型、UTC 时间、非空来源和明确类型的领域 payload。

M0-06 只定义 Event 数据对象，尚未实现 EventBus、发布、订阅、分发、队列、Redis Pub/Sub 或 Kafka。

## 精度与时间

- 价格、金额、数量、比例和盈亏等精确业务字段使用 `Decimal`，不使用 `float` 作为最终存储类型，也不做隐式舍入。
- 所有领域 `datetime` 必须包含时区；有效输入会统一转换为 UTC，naive datetime 会被拒绝。
- 核心领域模型使用 frozen Pydantic 模型，创建后不能直接修改。
- 领域模型与 SQLAlchemy ORM 完全分离；M0-06 不创建业务数据库表或 Alembic revision。
