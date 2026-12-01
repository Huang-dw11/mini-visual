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

uv sync --inexact
.venv/bin/python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
.venv/bin/python -m pytest
.venv/bin/ruff check app tests ../netlab
```

> 本机 `backend/.venv` 已用 Python 3.12.16 建好，Mininet/IPMininet 已装。
> P1 依赖清单在 `pyproject.toml`；用 `uv sync --inexact` 安装，
> 避免删掉 venv 里已有的本地 `mininet`/`ipmininet`。
> Python 版本固定 3.12，见根目录 `.python-version`。

## P1/P2 端点

- `GET /api/v1/health`（supervisor 离线时返回 `status=degraded`）
- `GET /api/v1/topology`（base JSON + `data/lab_state.json` + revision）
- `POST /api/v1/topology/apply`（把持久化配置推给 supervisor）
- `GET /api/v1/topology/supervisor`（supervisor 内存配置回读）
- `GET/POST /api/v1/experiments`
- `GET /api/v1/experiments/{id}`
- `POST /api/v1/experiments/{id}/start`（先 apply 当前配置）
- `POST /api/v1/experiments/{id}/stop`
- `GET/POST /api/v1/qos/classes`
- `GET/PUT/DELETE /api/v1/qos/classes/{id}`
- `GET/POST /api/v1/srv6/policies`
- `GET/PUT/DELETE /api/v1/srv6/policies/{id}`
- `POST /api/v1/srv6/policies/{id}/activate`（`{"active": true|false}`，原子切换）
- `GET /api/v1/telemetry/snapshot?experiment_id=`（离线 503）
- `GET /api/v1/events?experiment_id=`
- `WS /ws/telemetry?experiment_id=`

CRUD 会先写内存 + `data/lab_state.json`（revision+1），再调 supervisor
`apply`；apply 失败会回滚并返回 503。supervisor 离线时只持久化。

监督进程 IPC 见 [`../docs/ARCHITECTURE.md`](../docs/ARCHITECTURE.md#43-supervisor-ipcp1p2)；
无 root 时用 `netlab/scripts/mock_supervisor.py` 产生合成快照（支持 apply）。

完整 API 与数据模型见 [`../docs/ARCHITECTURE.md`](../docs/ARCHITECTURE.md)。

## 测试

- 模型/跨对象校验、CRUD/持久化/回滚、supervisor 命令构造、`tc -s` 解析、
  DSCP→ip_tos、WS 序列化；
- `tests/conftest.py` 把 socket/state 指到临时目录，测试不会连接真实 lab；
- 不在单元测试里启动真实 Mininet；真实拓扑测试放 `tests/` 并标记 `require_root`。
