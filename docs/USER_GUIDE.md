# QuantOS 使用手册（User Guide）

本手册面向希望在本地运行 QuantOS 进行美股量化研究、只读行情演练和运维监控的使用者。

---

## 1. 本地环境准备

1. 安装 Python 3.12 与 `uv`。
2. 在项目根目录同步依赖：
   ```bash
   uv sync --all-groups
   ```
3. 验证仓库路径与离线测试基线：
   ```bash
   .venv/bin/python tools/check_repo_path.py
   .venv/bin/pytest -q tests/unit tests/api
   ```

---

## 2. 安全配置 Alpaca 只读行情凭据（美股）

1. 前往 **[app.alpaca.markets](https://app.alpaca.markets/)** 注册免费模拟盘账号（注意：不是 `alphavantage.co`）。
2. 在 **Paper Trading → API Keys** 点击 **Generate New Key / Regenerate**，立刻保存成对的 **API Key** 和 **Secret Key**（Secret 只显示一次）。
3. 在本地终端（不要把密钥写进仓库内）运行以下脚本，将凭据存入仓库外部的私密文件 `~/.quantos_alpaca.env`：
   ```zsh
   read -s "k?请输入 Alpaca API Key: " && echo
   read -s "s?请输入 Alpaca Secret Key: " && echo
   umask 077
   cat > ~/.quantos_alpaca.env <<EOF
   export QUANTOS_ALPACA_API_KEY="${k//[[:space:]]/}"
   export QUANTOS_ALPACA_API_SECRET="${s//[[:space:]]/}"
   export QUANTOS_ALPACA_FEED="IEX_LIMITED"
   export QUANTOS_ALPACA_MARKET_DATA_ENDPOINT="https://data.alpaca.markets"
   EOF
   unset k s
   chmod 600 ~/.quantos_alpaca.env
   source ~/.quantos_alpaca.env
   ```
   > 如需以后打开新终端自动加载，可执行：`echo '[ -f ~/.quantos_alpaca.env ] && source ~/.quantos_alpaca.env' >> ~/.zshrc`

4. 运行离线配置诊断与只读行情 Smoke 验证：
   ```zsh
   .venv/bin/python -m quantos provider doctor --provider alpaca
   .venv/bin/python -m quantos provider doctor --provider alpaca --smoke \
     --write-evidence data/evidence/alpaca_smoke_sanitized.json
   ```
   当看到 `Alpaca smoke: PASSED` 且 `Trading API calls: 0` 时，说明你的美股只读行情通道已完全打通。

---

## 3. 一键下载美股研究池历史数据

QuantOS 内置了只读批量下载命令，默认预声明以下 11 只美股：
`AAPL, MSFT, GOOGL, AMZN, NVDA, META, TSLA, PDD, CRCL, NBIS, BRK.B`

```zsh
.venv/bin/python -m quantos research fetch-us-watchlist --start 2020-01-01
```

- 数据保存在 `data/raw/us_watchlist/`（已被 `.gitignore` 忽略，绝不会误传到 GitHub）。
- 同时生成 `data/raw/us_watchlist/manifest.json`，汇总每只股票的下载状态、Bar 数量和起止日期。
- 你也可以通过 `--symbols NVDA,MSFT,BRK.B` 指定自定义标的列表。

---

## 4. 运行美股只读影子策略演练与打开监控台

1. 用真实 Alpaca 日线驱动只读影子策略（零下单、全 `Decimal`）：
   ```zsh
   .venv/bin/python -m quantos shadow run --market us --live-alpaca
   ```
2. 启动本地 FastAPI 服务：
   ```zsh
   .venv/bin/uvicorn apps.api.main:app --port 8000
   ```
3. 浏览器访问 **`http://127.0.0.1:8000/ops/dashboard`**，可以一屏查看：
   - **US 行情源与实测证据**：配置脱敏状态、`SMOKE: PASSED` 徽章与证据哈希；
   - **CN 行情网关**：显式标注 `RESERVED_DEFERRED`（预留 A 股 QMT 接口，不阻塞美股）；
   - **Kill Switch 独立安全状态**：`STOP_NEW_ORDERS`、`CANCEL_OPEN_ORDERS`、`CLOSE_POSITIONS` 三项独立展示；
   - **双市场 Preflight 门禁表**与**策略运行期只读观测变量表**。

---

## 5. 美股治理证据核验流程（人工审批前）

1. 生成空白证据模板：
   ```zsh
   .venv/bin/python -m quantos governance init-us-evidence-template \
     --out data/evidence/us_governance_evidence_template.json
   ```
2. 人工核对 NYSE Arca / Nasdaq 官方规则文档 SHA-256 哈希与生效日期后填入模板（严禁伪造哈希）。
3. 核验并生成美股人工治理审查包：
   ```zsh
   .venv/bin/python -m quantos governance verify-us-evidence
   .venv/bin/python -m quantos preflight status --market us \
     --write-review-packet data/evidence/us_paper_review_packet.json
   ```
