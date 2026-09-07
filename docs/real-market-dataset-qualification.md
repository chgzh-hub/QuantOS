# Real-Market Dataset Qualification

## Scope Identity

多年真实市场数据必须先冻结 Provider、InstrumentKey、半开时间范围、timeframe、
adjustment 与 Adapter version，并生成稳定 range hash。M1-08A/B 的固定 identity 是
Tiingo、SPY/ARCX、`[2022-01-01, 2025-01-01)`、1d、NONE、Adapter v1。资格流程
不能根据后续结果修改该范围。

## Coverage Gate

expected sessions 只能来自显式 Trading Calendar。每个 Bar timestamp 必须匹配唯一
session close，并同时通过 Instrument Master、Decimal OHLCV 和 Bar quality 检查。
资格要求：

- expected sessions 大于 0；
- received 与 expected 相同；
- missing sessions 为 0；
- invalid 为 0；
- duplicate 为 0；
- overall 和逐年 coverage ratio 均为 1。

系统不得 forward-fill、复制相邻 Bar、用 weekday 补日历或用 fixture 顶替 live 失败。

## Corporate Action Safety

Corporate Action 与 raw Bar 是独立事实。安全状态包括：

- `safe_no_actions_in_scope`：完整 action 数据确认范围内没有 action；
- `actions_present_unsupported`：检测并保存了 action，但当前核算不支持完整经济效果；
- `action_data_unavailable`：Provider action 字段缺失或覆盖不可证明；
- `unknown`：无法安全归类。

分红或拆股存在时，事实必须保存；不能为了让数据“可研究”而删除、忽略或把 adjusted
价格冒充 raw 价格。

## Archival Snapshot Gate

当 Bars、Calendar、Instrument 和 Corporate Action components 全部持久化且 integrity
通过时，可以创建 raw/NONE archival Snapshot。Snapshot 必须绑定 Corporate Action
provenance；同 scope/content 的不同 UUID 应得到相同 snapshot hash。磁盘重载、hash
校验、离线 Bar 与 action 查询都必须通过。

## Research Eligibility Gate

eligibility 与 archival success 分离：

- 覆盖不完整：`blocked_data_coverage`；
- Calendar 或 Snapshot 无效：`blocked_reference_data`；
- action 数据不可用或状态未知：`blocked_unknown`；
- 存在当前不支持的 dividend/split：
  `blocked_corporate_actions`；
- 只有完整 raw/NONE 数据、有效引用与 Snapshot，且范围内无 action 时，才可标记
  `eligible_for_price_only_research`。

资格报告绑定 coverage hash、safety report hash、snapshot hash 与 semantics version，
并生成稳定 eligibility hash。该状态不是 Strategy 批准、收益承诺或投资建议。

## M1-08A/B Result

固定范围 expected/received 为 753/753，missing、invalid、duplicate 都为 0。
Tiingo action 字段完整，检测到 12 次现金分红、0 次拆股。归档 Snapshot、磁盘重载和
离线读取均通过，但 eligibility 为 `blocked_corporate_actions`。下一阶段若继续，
必须先实现并验证 Corporate-Action Portfolio Accounting，不能直接运行真实多年 OOS。
