# QuantOS

**安全优先、强审计、可复现的个人量化研究与交易基础平台（Safety-First Quantitative Platform）**

> [!WARNING]
> **安全与免责声明**
> QuantOS 遵循“默认关闭（Fail-Closed）”安全设计，当前默认处于 `PAPER_ENABLED = NO`、`LIVE_ENABLED = NO` 状态。本项目仅用于量化研究、确定性回测与受控模拟盘工程实践，**不构成任何投资建议，不保证任何历史或未来收益，严禁在未经完整人工治理审批与测试验证的情况下接入真实资金。**

---

## 为什么选择 QuantOS？（核心优势）

相比传统的轻量级脚本或松散交易框架，QuantOS 从第一天起就按**机构级工程安全与审计标准**设计，核心优势包括：

1. **铁律级架构隔离，风控永不可绕过**
   - 策略代码严禁直接访问券商 API、数据库表、本地 Parquet 文件或保存密钥。
   - 所有交易意图必须严格经过统一主链路：
     ```mermaid
     flowchart LR
       S["Strategy (策略)"] --> Sig["Signal (信号)"] --> P["Portfolio (组合)"] --> OI["OrderIntent (委托意图)"] --> RE["RiskEngine (风控引擎)"] --> EE["ExecutionEngine (执行引擎)"] --> BA["BrokerAdapter (券商适配)"]
     ```
2. **全链路 `Decimal` 精确财务计算**
   - 价格、数量、手续费、滑点、复权与资金账务全面使用 Python `Decimal`，严禁 `float` 污染，避免浮点累计误差。
3. **不可变数据集快照（Immutable Dataset Snapshot）与防未来函数**
   - 所有回测必须绑定带 SHA-256 内容哈希的不可变快照；支持点对点历史（Point-in-Time History）、严格单调时钟、显式公司行为（分红/拆股）账务处理、样本外（OOS）隔离与 Walk-Forward 验证，杜绝未来函数与数据泄露。
4. **三开关独立 Kill Switch 与人工治理门禁**
   - 严格区分三项独立安全动作：`STOP_NEW_ORDERS`（撤销未消费风控授权）、`CANCEL_OPEN_ORDERS`（撤单）、`CLOSE_POSITIONS`（平仓，默认显式关闭），绝不混为一谈。
   - 任何测试通过或行情联调成功都不会自动开启模拟盘或实盘，必须经过显式的人工治理审批。
5. **一屏化只读运维监控台（Web Ops Dashboard）**
   - 吸收了成熟桌面端（如 VeighNa Studio）的一屏化监控体验，基于 FastAPI 提供零外部 CDN、零密钥泄露的暗色运维控制台（`/ops/dashboard`），实时呈现双市场 Provider 脱敏状态、Preflight 门禁表、策略运行期只读观测变量与 Kill Switch 状态。
6. **美股优先（Alpaca）+ A 股接口预留（QMT 网关）双市场架构**
   - 当前主推进美股（US-First，通过 Alpaca 只读 Market Data 端点获取行情，`Trading API calls = 0`）；同时完整保留 A 股（CN）与 Windows QMT 只读行情网关协议，单市场独立演进、互不阻塞。
7. **极高的工程质量门禁**
   - 全仓库采用 Python 3.12 + `uv` + `ruff` + `mypy --strict`（740+ 源码文件零类型错误）+ 2600+ 自动化单元测试与 API 测试。

---

## 快速上手（3 分钟体验）

### 1. 环境安装
要求 Python `>=3.12,<3.13` 与 [uv](https://docs.astral.sh/uv/)：

```bash
git clone <你的-github-仓库地址>
cd QuantOS
uv sync --all-groups
```

### 2. 运行离线质量门禁与测试
```bash
.venv/bin/python tools/check_repo_path.py
.venv/bin/ruff check .
.venv/bin/mypy
.venv/bin/pytest -q tests/unit tests/api
```

### 3. 体验离线 Preflight 与只读影子策略演练
```bash
# 查看美股优先（A 股预留）离线 Preflight 状态
.venv/bin/python -m quantos preflight status --market us

# 运行一次零下单、全 Decimal 的美股只读影子策略演练
.venv/bin/python -m quantos shadow run --market us
```

### 4. 启动只读运维监控台
```bash
.venv/bin/uvicorn apps.api.main:app --port 8000
```
浏览器打开 **`http://127.0.0.1:8000/ops/dashboard`** 即可查看一屏化运维监控面板。

---

## 常用 CLI 命令速查

| 命令 | 说明 |
| :--- | :--- |
| `python -m quantos provider doctor --provider alpaca` | 离线检查 Alpaca 运行期配置存在性（零网络、零密钥回显） |
| `python -m quantos provider doctor --provider alpaca --smoke --write-evidence data/evidence/alpaca_smoke_sanitized.json` | 显式运行 Alpaca 只读行情验证并导出脱敏证据 |
| `python -m quantos preflight status --market us` | 查看美股优先通道的 Preflight 门禁与阻塞清单 |
| `python -m quantos shadow run --market us --live-alpaca` | 拉取 Alpaca 真实只读 `SPY/QQQ` 行情运行影子策略观测（零下单） |
| `python -m quantos research fetch-us-watchlist --start 2020-01-01` | 一键下载预声明 11 只美股（七姐妹 + PDD/CRCL/NBIS/BRK.B）原始日线数据 |
| `python -m quantos snapshot inspect --root <dir>` | 巡检本地不可变 DatasetSnapshot 完整性 |
| `python -m quantos governance init-us-evidence-template --out <path>` | 生成美股元数据与官方规则证据空白模板 |
| `python -m quantos governance verify-us-evidence` | 严格校验人工填写的美股官方规则与元数据证据 |

---

## 文档导航

- **新手与操作员使用手册**：[docs/USER_GUIDE.md](docs/USER_GUIDE.md)
- **工程安全规范（必读）**：[AGENTS.md](AGENTS.md)
- **开源贡献指南**：[CONTRIBUTING.md](CONTRIBUTING.md)
- **历次开发里程碑归档（M0–M6）**：[docs/MILESTONES.md](docs/MILESTONES.md)
- **开源协议**：[LICENSE](LICENSE)（Apache License 2.0）
