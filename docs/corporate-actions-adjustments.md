# Corporate Action 与历史价格复权

M0-15 建立公司行动事实、累计复权因子和历史 Bar 价格转换骨架。它不下载真实公司行动，不计算真实市场因子，也不包含策略、回测、风控、订单、模拟盘或实盘能力。

## 三类数据

- Raw Price：`LocalBarStore` 中未经复权的标准 OHLCV Bar，是唯一持久化的 Bar。
- Corporate Action：分红、送股、拆股、反向拆股和配股等公司行动事实。
- Adjustment Factor：供应方或上游已经明确标准化、可直接应用的累计复权因子。

Corporate Action 与 Adjustment Factor 是不同事实。`source_action_ids` 可以关联来源行动，但 QuantOS 当前不会从公司行动自动推导因子，尤其不会自行猜测配股、税务或不同市场供应商口径。

## 数学语义

唯一公式是：

```text
adjusted_price = raw_price * cumulative_factor
```

FORWARD 与 BACKWARD 因子独立存储。Provider 不会对一套因子取倒数来伪造另一种口径，也不会在查询时现场累乘 Corporate Action delta。

复权只作用于 `open`、`high`、`low`、`close`。第一版保持原始 `volume`，不擅自实现 split-adjusted volume。

所有计算使用 `Decimal`，不经过 float。结果保留 Decimal 乘法精度，不按 Instrument `tick_size` 四舍五入，因为历史复权价通常不需要落在可交易报价档位上。

## Trading Date 与无前视

Bar 的交易日不能用 `bar.timestamp.date()` 推测。`BarAdjustmentService` 必须通过已存的 Trading Calendar 查找满足下式的明确 Session：

```text
session.open_time <= bar.timestamp < session.close_time
```

找到唯一 Session 后使用其独立 `trading_date`。没有匹配 Session 时失败；同一 timestamp 匹配多个 Session 说明 Reference 数据异常，也会失败。

因子选择规则是：在相同 Instrument 和 AdjustmentType 下，只从 `effective_date <= trading_date` 的记录中选择日期最新的一条。未来因子绝不参与历史 Bar。若没有已生效因子，FORWARD/BACKWARD 请求抛出 `DataNotAvailableError`，不会默认使用 factor=1，也不会返回 raw Bar 冒充复权结果。

`announced_at` 表示市场何时获知行动事实，`payment_date` 表示支付日期；复权选择只依据 Adjustment Factor 自己明确的 `effective_date`，不会拿 payment date 或 announced time 猜生效日。

## 不可变性与结果来源

`Bar` 是 frozen 领域对象。复权创建新的 Bar，并在转换后重新执行 BarQualityValidator；绝不修改输入，也绝不把 adjusted Bar 写回 `LocalBarStore`。

`BarsResult.adjustment` 明确声明 NONE、FORWARD 或 BACKWARD。复权结果同时提供 `adjustment_source`；NONE 结果不得声明复权来源。

## Reference 存储

PostgreSQL `instruments` 仍是唯一权威 Instrument Master。Reference ingestion 在写文件前通过 `InstrumentReferenceService` 校验 UUID 与 symbol/exchange 一致；Parquet Store 本身不连接 PostgreSQL。

Corporate Action 与 Adjustment Factor 使用独立 Reference manifest 命名空间：

```text
data/parquet/reference/
├── manifest.json
├── calendars/exchange=<EXCHANGE>/year=<YYYY>/sessions-<file-id>.parquet
├── corporate_actions/exchange=<EXCHANGE>/year=<YYYY>/actions-<file-id>.parquet
└── adjustment_factors/exchange=<EXCHANGE>/adjustment=<FORWARD|BACKWARD>/year=<YYYY>/factors-<file-id>.parquet
```

两种 schema version 当前均为 `1`。UUID 存稳定字符串，日期使用 Arrow `date32`，时间使用 UTC timestamp，金额、比例和 factor 使用 `decimal128(38,18)`。未知版本 fail closed。

写入继续采用 single-writer 的 staging、完整校验、备份旧分区、替换、manifest-last、清理流程。完全相同事实用新 ingestion ID 可幂等跳过；UUID 重绑定或相同 Instrument/date/type 的不同 factor 会拒绝，禁止静默覆盖。

## 当前局限

- 没有真实数据供应商、网络请求或自动下载。
- 没有从 Corporate Action 自动计算真实复权因子。
- 没有税务或股息再投资模型。
- 没有 point-in-time announcement knowledge 或 survivorship-safe research。
- 所有测试因子均为明确标注的 synthetic test data。
- 没有 adjusted Bar 持久化或缓存。
- 没有真实交易所日历内置规则；只相信显式导入的 Session。
- 没有因子缺口填补、future factor 回填或默认 factor=1。
- 没有调整 volume。
- 没有 PostgreSQL Corporate Action/Factor 表或 Alembic migration。
- 没有 Redis 业务逻辑、API、EventBus 发布、Audit 写入、策略或交易能力。
