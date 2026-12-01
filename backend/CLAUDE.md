# Backend — Claude Code 规则

## 先读

- `../docs/ARCHITECTURE.md`（组件边界、数据模型、API/WS、遥测）
- `../docs/DEVELOPMENT.md`（环境、Mininet venv、FRR/SRv6）
- `README.md`（本目录）

## 技术栈

Python 3.12（uv venv）、FastAPI、Pydantic v2、WebSocket、SQLite。
Mininet/IPMininet 只通过 supervisor 调用；backend 不以 root 运行。

## 边界

```text
api/         thin routes；不写业务逻辑
core/        配置、日志、异常、依赖注入
models/      Pydantic v2 + 持久化模型
services/    experiment / topology / srv6 / qos
telemetry/   采集、速率换算、聚合、历史
agents/      supervisor 客户端 / 协议
ws/          WebSocket hub
```

- 路由 → service → supervisor client；不要在路由里执行命令。
- 所有外部命令用参数列表（`subprocess.run([...])`），禁止 `shell=True`；
  不把用户输入拼进 `tc`/`ip`。
- supervisor 只接受 allowlist：`tc`、`ip`、`iperf3`、`ping`、`traceroute6`、
  `tcpdump`（按需）。不要提供任意 shell 端点。
- backend 默认绑定 `127.0.0.1`；大创阶段不做认证。
- 改数据模型时同步：Pydantic、前端 `src/types/`、`docs/ARCHITECTURE.md`。

## 本机环境

- 系统 Python 3.14；项目用 uv 的 3.12（`backend/.venv`）。
- Mininet 源码 `/home/hdw/mininet`（2.3.1b4）；venv 里从
  `../references/mininet` 或 `/home/hdw/mininet` 安装，不要迁移源码。
- IPMininet v1.3.1 从 `../references/ipmininet` 安装（`--no-deps`）。
- FRR 10.5.1 已安装（apt），daemon 在 `/usr/lib/frr`，启动 supervisor 时
  需 `PATH=/usr/lib/frr:$PATH`。`seg6_enabled=0`；只在 VM 内节点 netns 开启。
- 先跑 `../scripts/check-env.sh`。

## 常用命令

```bash
cd backend
uv venv --python 3.12
source .venv/bin/activate
uv pip install -e ../references/mininet
uv pip install --no-deps ../references/ipmininet
uv pip install "mako>=1.1,<1.5" setuptools
uv sync --inexact
.venv/bin/python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
.venv/bin/python -m pytest
.venv/bin/ruff check app tests ../netlab
```

## 规则

- Python 3.12、类型标注、Ruff、pytest。
- API 统一 `/api/v1`；错误统一 JSON；不返回 traceback。
- 遥测：1 Hz 聚合；单位 Mbps/ms/%；处理计数器回绕/重置。
- 所有会改网络的测试标记 `require_root`，只在 VM 内跑。
- 不引入 Docker/K8s/微服务/NATS；不要提前做完整 PCE/SRv6-PM。
- 不在单元测试里启动真实 Mininet；用固定 `tc -s` 文本做解析测试。
