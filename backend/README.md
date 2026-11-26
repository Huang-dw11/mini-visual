# Backend

FastAPI 服务：实验编排、拓扑/策略/QoS 管理、遥测聚合、WebSocket 推送。

## 职责

```text
app/api/          REST 路由（thin）
app/core/         配置、日志、异常、依赖注入
app/models/       Pydantic v2 模型、SQLite 持久化
app/services/     experiment / topology / srv6 / qos
app/telemetry/    采集、速率换算、聚合、历史
app/agents/       Mininet supervisor 客户端与协议
app/ws/           WebSocket hub
```

## 边界

- backend **不以 root 运行**；
- Mininet/FRR/tc 只通过 supervisor 的受限接口调用；
- 路由层不直接执行命令，统一 service → supervisor client；
- 所有节点命令走 allowlist，禁止任意 shell。

## 计划中的命令

```bash
cd backend
uv venv --python 3.12
source .venv/bin/activate

# 本地 Mininet + IPMininet（避免 GitHub 依赖）
uv pip install -e ../references/mininet
uv pip install --no-deps ../references/ipmininet
uv pip install "mako>=1.1,<1.5" setuptools

uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
uv run pytest
uv run ruff check .
```

> 本机 `backend/.venv` 已用 Python 3.12.16 建好，Mininet/IPMininet 已装。
> 依赖清单（`pyproject.toml`）在 P1 初始化时创建；当前仓库只有目录骨架。
> Python 版本固定 3.12，见根目录 `.python-version`。

## P1 端点

- `GET /api/v1/health`
- `GET /api/v1/topology`
- `POST /api/v1/experiments`
- `POST /api/v1/experiments/{id}/start`
- `POST /api/v1/experiments/{id}/stop`
- `GET /api/v1/telemetry/snapshot?experiment_id=`
- `WS /ws/telemetry?experiment_id=`

完整 API 与数据模型见 [`../docs/ARCHITECTURE.md`](../docs/ARCHITECTURE.md)。

## 测试

- 模型校验、命令构造（mock subprocess）、`tc -s` 解析、WS 序列化；
- 不在单元测试里启动真实 Mininet；真实拓扑测试放 `tests/` 并标记 `require_root`。
