# QuantOS

QuantOS 是一个处于早期开发阶段的个人量化交易系统工程。本仓库当前仅包含项目骨架、基础配置和质量检查工具，不包含策略、回测、风控、模拟盘、实盘或券商接入能力。

> [!WARNING]
> QuantOS 当前不具备真实交易能力，禁止用于真实资金交易。即使未来加入回测功能，历史回测结果也不能保证未来收益。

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

## 启动开发 API

在仓库根目录运行：

```bash
uv run uvicorn apps.api.main:app --host 127.0.0.1 --port 8000
```

当前 API 只用于验证 QuantOS 的基础应用设施：

- `GET /health`：返回服务版本与运行环境等非敏感健康信息
- `GET /ready`：确认应用已经启动且 Settings 可以正常加载

它不包含数据库、策略、回测、风控、订单、持仓、模拟盘、实盘或券商接入能力，禁止用于真实资金交易。

## 质量检查

运行测试：

```bash
uv run pytest
```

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
M0-04 当前阶段
```

本项目不承诺或宣传任何投资收益。
