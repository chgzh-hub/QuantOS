# 贡献指南（Contributing to QuantOS）

欢迎所有量化交易与工程安全爱好者一起完善 QuantOS！在提交 Issue 或 Pull Request 之前，请务必阅读以下规范。

## 1. 必须遵守的核心红线

在编写任何代码之前，请先阅读 [AGENTS.md](AGENTS.md)，并确保你的改动严格遵守：

- **绝不提交任何凭据与真实行情数据**：严禁将 `.env`、API Key、Secret、账号信息或第三方原始行情文件提交到 Git。
- **风控不可绕过**：策略代码不得直接调用券商 API、修改持仓或绕过 `RiskEngine`。
- **财务精度使用 `Decimal`**：价格、数量、手续费、滑点、净值计算严禁使用 `float`。
- **绝不自动开启交易授权**：任何测试通过或功能合并都不得将 `PAPER_ENABLED` 或 `LIVE_ENABLED` 设为 `True`。
- **防未来函数**：回测与指标计算严禁使用未来数据或静默前向填充缺失行情。

## 2. 提交 PR 前的本地门禁检查

每个 Pull Request 必须保证以下命令全部通过（0 错误、0 警告阻塞）：

```bash
.venv/bin/python tools/check_repo_path.py
.venv/bin/ruff check .
.venv/bin/mypy
.venv/bin/pytest -q tests/unit tests/api
```

## 3. 推荐的贡献方向

- 新增可复现的只读研究策略模板与回测回归测试；
- 完善美股/A 股官方市场规则与交易日历适配器；
- 扩展只读监控台（`/ops/dashboard`）的可视化图表与回测对比视图；
- 扩展外部只读数据源或网关适配（例如 IB、CTP/VeighNa RPC 网关桥接，需严格遵循适配器边界）。
