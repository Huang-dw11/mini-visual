# 开发说明

## 1. 前端选型与前后端分离

### 1.1 Vue 3 还是 React？

**推荐：Vue 3 + Vite + TypeScript。**

理由：

| 维度 | Vue 3 | React |
|---|---|---|
| 项目形态 | 仪表盘/表单/图表为主，SPA 足够 | 同样适合 |
| 上手成本 | `<script setup>` 模板直观，小团队快 | 需要理解 hooks/状态模型 |
| 图表/拓扑 | ECharts、AntV X6 都是框架无关的 | React Flow 生态更强 |
| 中文资料 | 多，适合大创团队 | 多，但更偏英文 |
| 状态管理 | Pinia 简洁 | Zustand/Redux 可选 |
| 依赖体积 | 较小 | 取决于生态 |

**什么时候改选 React：**

- 团队已经熟悉 React；
- 你确定要用 **React Flow** 做可编辑拓扑/节点式 UI；
- 需要某些只有 React 生态的组件。

即使改 React，整体架构不变：Vite + TS + ECharts + FastAPI + WebSocket。

### 1.2 推荐前端栈

```text
Vue 3 + Vite + TypeScript
├─ Vue Router          页面路由
├─ Pinia               实验/遥测/选择状态
├─ ECharts             拓扑、流动线、时序图
├─ Naive UI 或 Element Plus   表单/表格/布局（二选一）
└─ AntV X6（可选）     拓扑/路径编辑；不要和 ECharts 抢同一块画布
```

- 用 **Vite SPA**，不要 Nuxt/SSR：本项目没有 SEO、首屏 SSR 需求。
- TypeScript 开 `strict`；`src/types/` 与后端模型同构。
- ECharts 封装成一个 `useChart`/`EChart` 组件，避免每个页面重复 init/dispose。
- 拓扑先 ECharts-only；只有确实需要拖拽编辑/端口/路径编辑时才加 X6。

#### React Flow vs AntV X6

| | React Flow | AntV X6 |
|---|---|---|
| 框架 | React 专用 | 框架无关；Vue 用 `@antv/x6-vue-shape` |
| 强项 | React 原生 DX、节点/边状态、自定义组件 | 图编辑原语：ports/anchors、连线路由、snapline、history、stencil |
| 拓扑编辑 | 好 | 更偏“图形编辑器”，内置编辑能力更完整 |
| 流量动画 | 需自定义 SVG/CSS 或 edge-flow | 可做，但不是核心强项 |
| 本项目 | 只有整体切 React 才考虑 | Vue 团队首选；只用于编辑页 |

**结论：不要因为 React Flow 切 React。** 你熟 Vue，而 ECharts/X6 都是框架无关的。
流量动画用 **ECharts**（`lines` + `effect`），拓扑编辑用 **X6**；React Flow 的优势是
React 原生开发体验，不是“功能一定更多”。两者都开源（MIT），但没必要同时引入。

### 1.3 前后端分离：要

**结论：要分离，但用 monorepo 放两个应用，不做微服务。**

```text
开发期
┌──────────────┐        ┌──────────────────┐
│ Vite :5173   │ ─────► │ FastAPI :8000    │
│ Vue SPA      │ 代理   │ REST + WebSocket │
└──────────────┘        └────────┬─────────┘
                                 │ UNIX socket
                        ┌────────▼─────────┐
                        │ Mininet supervisor│ (root, VM)
                        └──────────────────┘

演示/生产
┌──────────────────────────────────────────┐
│ FastAPI :8000                            │
│  ├─ /api/v1/*                            │
│  ├─ /ws/*                                │
│  └─ /  → frontend/dist（同源静态托管）    │
└──────────────────────────────────────────┘
```

- 开发期 Vite 代理 `/api` 和 `/ws`，避免 CORS；
- 演示期 `npm run build`，FastAPI 托管 `frontend/dist`，同源；
- API 用 OpenAPI（FastAPI 自动生成）；前端类型可手写或 `openapi-typescript` 生成；
- 认证不做；服务绑定 `127.0.0.1`/VM 内网。

Vite 代理示例（`frontend/vite.config.ts`）：

```ts
export default defineConfig({
  plugins: [vue()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    proxy: {
      '/api': { target: 'http://127.0.0.1:8000', changeOrigin: true },
      '/ws':  { target: 'ws://127.0.0.1:8000', ws: true },
    },
  },
})
```

## 2. 环境要求

| 组件 | 当前机器 | 目标 | 说明 |
|---|---|---|---|
| OS | Ubuntu 26.04 LTS | Ubuntu 24.04/26.04 VM | 4 vCPU / 8 GB RAM / 40 GB 磁盘起 |
| Python | 系统 3.14.4 | **3.12.x（uv）** | IPMininet v1.3.1 要求；不要用 3.14 跑 |
| Mininet | `/home/hdw/mininet`，2.3.1b4 | 保持现状 | 已编译安装；**不要迁移进项目** |
| FRR | **10.5.1 已安装（apt）** | apt 10.5.1 或 10.7.1 | IPMininet 要求 >= 9；OSPFv3/SRv6 示例实测可用 |
| IPMininet | **v1.3.1 已安装到 backend/.venv** | **v1.3.1（mimi-net）** | 用 `references/` 本地源码安装 |
| Node.js | 24.22.3 | 20+ | Vite 前端 |
| npm | 11.19.1 | 10+ | 或 pnpm，二选一 |

> 本机 `seg6_enabled = 0`，但 IPMininet 会在每个实验节点的 netns 内开启，
> 不需要改宿主机。FRR 10.5.1 已安装；P0 的剩余项是 AppArmor/PATH 细节，
> 见 3.1。先跑 `./scripts/check-env.sh` 看现状。

## 3. 首次环境搭建（VM 内）

### 3.1 系统包与 FRR

```bash
sudo apt update
sudo apt install -y \
  git curl build-essential python3-dev python3-venv \
  openvswitch-switch frr frr-pythontools apparmor-utils \
  iproute2 iputils-ping traceroute tcpdump iperf3 netcat-openbsd
```

> **Mininet 已经装好**：源码在 `/home/hdw/mininet`（git commit `119e717`，
> 2.3.1b4），`mn` 在 `/usr/local/bin/mn`。不要再 `apt install mininet`
> 覆盖它，也不要把它复制进项目。
>
> **FRR 版本**：当前 Ubuntu 26.04 的 apt 候选是 **10.5.1**，满足 IPMininet
> “FRR >= 9（mgmtd）”的要求。IPMininet v1.3.1 的官方安装脚本固定 10.7.1，
> 但 apt 10.5.1 实测可跑 OSPFv3 + SRv6 示例；如果遇到配置不兼容，再考虑源码编译 10.7.1。

**FRR 安装后的三个必要步骤**（Ubuntu 26.04 实测）：

1. **daemon 加入 PATH**：apt 把 `zebra`/`ospf6d` 等放在 `/usr/lib/frr`，
   不在默认 `PATH`；否则 IPMininet 报 `[ospfd] is not available in $PATH`。
   运行时统一用：

   ```bash
   sudo env PATH=/usr/lib/frr:$PATH backend/.venv/bin/python ...
   ```

2. **root 加入 frr 组**（IPMininet installer 也会做）：

   ```bash
   sudo usermod -a -G frr,frrvty root
   getent group frr frrvty
   ```

3. **AppArmor**：Ubuntu 的 FRR profile 只允许 `/etc/frr`、`/run/frr`、
   `/var/log/frr`、`/var/tmp/frr`，而 IPMininet 把 daemon 配置和 pid 写到
   `/tmp`。dmesg 会出现 `apparmor="DENIED" ... /tmp/ospfd_r1.cfg`。
   实验 VM 内先设为 complain 模式（可恢复）：

   ```bash
   sudo aa-complain /etc/apparmor.d/ospfd /etc/apparmor.d/ospf6d
   # 实验结束后恢复：
   # sudo aa-enforce /etc/apparmor.d/ospfd /etc/apparmor.d/ospf6d
   ```

   如果不想放宽 AppArmor，也可以在 `/etc/apparmor.d/local/` 里只放行
   `/tmp/ospfd_*`、`/tmp/ospf6d_*` 的读写，再 reload profile。

检查：

```bash
mn --version
/usr/lib/frr/zebra -v
ip -6 route show | head
sysctl net.ipv6.conf.all.seg6_enabled
./scripts/check-env.sh
```

SRv6 的 `seg6_enabled` 由 IPMininet 在每个实验节点的 netns 内设置；
**不需要**在宿主机全局开启，也不要改宿主机 sysctl。宿主机
`net.ipv6.conf.all.seg6_enabled=0` 不影响实验。

### 3.2 Python 3.12 + uv

```bash
# 安装 uv（如果还没有）
curl -LsSf https://astral.sh/uv/install.sh | sh

cd mini-visual

# 安装 Python 3.12（uv 管理，不影响系统 Python 3.14）
uv python install 3.12
uv python find 3.12

# 创建 backend 虚拟环境
cd backend
uv venv --python 3.12
source .venv/bin/activate
```

> **本机已处理**：3.12.16 已装在
> `~/.local/share/uv/python/cpython-3.12.16-linux-x86_64-gnu/`，
> `backend/.venv` 已建好。新机器若 `uv python install 3.12` 因镜像
> 403/连接重置失败（本机遇到过 ghfast.top 403），可以直接下载 standalone
> tarball 解压到 uv 的 Python 目录：
>
> ```bash
> PYDIR="$HOME/.local/share/uv/python/cpython-3.12.16-linux-x86_64-gnu"
> URL="https://github.com/astral-sh/python-build-standalone/releases/download/20261110/cpython-3.12.16%2B20261110-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz"
> mkdir -p "$PYDIR"
> curl -L -o /tmp/cpython-3.12.16.tar.gz "$URL"
> tar -xzf /tmp/cpython-3.12.16.tar.gz -C "$PYDIR" --strip-components=1
> uv python find 3.12
> ```
>
> 版本号/日期以 `uv python list` 显示为准；下载慢时用浏览器下载再拷入即可。

### 3.3 把 Mininet 装进 3.12 venv

系统 `mn` 用的是 `/usr/bin/python`（3.14）；项目的拓扑脚本要用 venv 的
Python 3.12，所以需要在 venv 里也有一份 `mininet` Python 包。

**优先用 IPMininet 固定的 mimi-net 分支**（已拉到 `references/mininet/`）：

```bash
# 当前目录：backend/
uv pip install -e ../references/mininet
.venv/bin/python -c "import mininet; print(mininet.__file__)"
```

如果只想用本机已有的官方 Mininet 2.3.1b4：

```bash
uv pip install -e /home/hdw/mininet
# 或：MININET_DIR=/home/hdw/mininet uv pip install -e "$MININET_DIR"
.venv/bin/python -c "import mininet; print(mininet.__file__)"
```

> 两个来源二选一，不要同时装。`mn`/`mnexec` 仍用系统安装的
> `/usr/local/bin/mn`、`/usr/bin/mnexec`；venv 只提供 Python 包。
> 本项目脚本统一用 `sudo backend/.venv/bin/python ...`。
>
> **不要创建名为 `mininet/` 的项目顶层目录**：它会与 `import mininet` 冲突，
> 在项目根目录运行 Python 时会遮蔽真正的 Mininet 包。拓扑/配置目录叫 `netlab/`。

### 3.4 安装 IPMininet v1.3.1

```bash
# 当前目录：backend/
uv pip install --no-deps ../references/ipmininet
uv pip install "mako>=1.1,<1.5" setuptools

.venv/bin/python -c "import ipmininet; print(ipmininet.__file__)"
```

- `--no-deps` 是为了跳过 IPMininet `pyproject.toml` 里的
  `mininet @ git+https://github.com/mimi-net/mininet.git`；Mininet 已在 3.3 装好。
- 如果你的网络能直连 GitHub，也可以：
  `uv pip install "git+https://github.com/mimi-net/ipmininet.git@v1.3.1"`。
- **不要直接跑 `python -m ipmininet.install -a`**：它会从 GitHub 重新 clone
  Mininet/FRR，可能覆盖现有安装。FRR 已用 apt 装好，不需要它再编译。

### 3.5 验证 SRv6

```bash
# 当前目录：backend/
# 不需要 sudo sysctl 改宿主机；IPMininet 在节点 netns 内设置 seg6_enabled。
.venv/bin/python - <<'PY'
from ipmininet.srv6 import check_srv6_compatibility
print("srv6 compatible:", check_srv6_compatibility())
PY

# 宿主机这个值是 0 也没关系：
sysctl net.ipv6.conf.all.seg6_enabled
```

再跑 IPMininet 官方的 SRv6 示例（root，VM 内）：

```bash
cd ..
sudo env PATH=/usr/lib/frr:$PATH \
  backend/.venv/bin/python -m ipmininet.examples --topo=ipv6_segment_routing
```

在 Mininet CLI 里等 OSPFv3 收敛（约 7–10 s），然后用 **IPv6 地址**（不要用主机名，
`ping6 h4` 会解析成 IPv4）验证：

```text
mininet> h4 ip -6 addr show dev h4-eth0
mininet> h1 ping -6 -c 10 -i 1 <h4 的 IPv6 地址>
mininet> h1 ip -6 route get <h4 的 IPv6 地址>
mininet> r3 ip -6 rule list
mininet> r3 ip -6 route show table 1
```

预期：ping 在 OSPFv3 收敛后成功；`h1` 的路由显示
`encap seg6 mode inline segs [...]`；`r3` 有 `End.X` 的 local SID 路由。

项目自带的 P1 垂直切片（OSPFv3 + 一条 SRv6 policy + 一个 HTB class）：

```bash
sudo env PATH=/usr/lib/frr:$PATH \
  backend/.venv/bin/python netlab/scripts/verify_p1.py
```

预期输出以 `RESULT: srv6=PASS qos=PASS data=PASS` 结束。

P2 自检（三个 DSCP class + live apply + r3 备路径；先停掉其他 lab）：

```bash
backend/.venv/bin/python netlab/scripts/stop_topology.py
sudo env PATH=/usr/lib/frr:$PATH \
  backend/.venv/bin/python netlab/scripts/verify_p2.py
```

预期输出以
`RESULT: classes=PASS primary=PASS backup=PASS restore=PASS` 结束；
它会检查三条 iperf3 流都被 DSCP 分类到对应 HTB class、r1 的 primary
encap 路由走 r1-eth0，切到 backup 后走 r1-eth1（r3 方向），再切回 primary。

> 如果 `check_srv6_compatibility()` 为 False，先确认内核带 SRv6、
> IPMininet 在节点 netns 内设置了 `seg6_enabled=1`、以及你用的是 venv 里的
> IPMininet。宿主机全局 `seg6_enabled=0` 不影响实验。

### 3.6 前端

```bash
cd frontend
npm install
npm run dev        # http://127.0.0.1:5173
npm run type-check
npm run build
```

`frontend/` 已初始化 Vue 3 + Vite + TS + Pinia + Vue Router + ECharts，
不需要再跑 `npm create vite`。

## 4. 开发工作流

### 4.1 后端

```bash
cd backend
uv sync --inexact      # 保留 venv 里的 mininet/ipmininet
.venv/bin/python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- 路由放 `app/api/`，业务放 `app/services/`；
- 数据模型放 `app/models/`；
- 采集/聚合放 `app/telemetry/`；
- supervisor 客户端/协议放 `app/agents/`；
- 不要从路由直接调用 Mininet；统一走 service → supervisor client。

### 4.2 前端

```bash
cd frontend
npm run dev        # http://127.0.0.1:5173
npm run build
npm run type-check
```

### 4.3 Mininet（VM 内，root）

```bash
# 在项目根目录执行
# 启动一个拓扑（P1 完成后）
sudo backend/.venv/bin/python netlab/scripts/run_topology.py \
  --topology netlab/topologies/lab_basic.py

# 停止/清理
sudo backend/.venv/bin/python netlab/scripts/stop_topology.py --all
```

- 只用专用 VM；不要在宿主机跑；
- 清理前先确认没有其他实验在跑；
- `mn -c` 只在 VM 内、确认无其他 namespace 时使用。

### 4.4 P2 端到端启动与复验

P1/P2 的 supervisor 以 root 运行，backend 以普通用户运行，两者通过
`data/supervisor.sock`（JSON Lines）通信。**改动 supervisor 代码（如 P2 的
`apply` 命令）后必须停止旧进程再重启**，否则它仍在跑内存里的 P1 代码。

```bash
# 终端 A（VM 内，root）：启动拓扑 + HTB + SRv6 + 1 Hz 采集
sudo env PATH=/usr/lib/frr:$PATH \
  backend/.venv/bin/python netlab/scripts/run_topology.py

# 终端 B（普通用户）：backend
cd backend
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# 终端 C：前端开发服务器（代理 /api、/ws）
cd frontend
npm run dev
```

浏览器打开 `http://127.0.0.1:5173`，在页面右上角点 **Start**（如果
supervisor 已 autostart，则直接显示 running）。也可以直接构建后由
FastAPI 同源托管：

```bash
cd frontend && npm run build
cd ../backend && uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
# http://127.0.0.1:8000/topology
```

**无 root / 只开发前端**：用合成 supervisor，协议相同：

```bash
backend/.venv/bin/python netlab/scripts/mock_supervisor.py
# 另一个终端启动 backend；页面可看到拓扑、链路速率、voice 曲线
```

**停止**：

```bash
backend/.venv/bin/python netlab/scripts/stop_topology.py
sudo aa-enforce /etc/apparmor.d/ospfd /etc/apparmor.d/ospf6d   # 如之前 complain
```

P2 复验（VM 内，按 `docs/ROADMAP.md` 的验收项）：

```bash
# 1) 三个 class 与两条 policy 出现在页面/API
curl -s http://127.0.0.1:8000/api/v1/topology | python3 -m json.tool

# 2) 创建/修改 class，观察 tc 与曲线（示例：临时新增 gaming）
curl -s -X POST http://127.0.0.1:8000/api/v1/qos/classes \
  -H 'content-type: application/json' \
  -d '{"id":"gaming","name":"Gaming","dscp":[18],"priority":4,
       "bandwidth_share":0,"queue":{"kind":"htb","rate_mbps":1,
       "ceil_mbps":10,"priority":4},"color":"#a78bfa"}'
# supervisor 运行中会立即 apply；页面 QoS 曲线出现 gaming，tc -s 有 5:40

# 3) 从主路径切到备路径（原子，记录 policy_changed）
curl -s -X POST http://127.0.0.1:8000/api/v1/srv6/policies/voice-backup/activate \
  -H 'content-type: application/json' -d '{"active":true}'
# r1 上 ip -6 route get <h2> 应从 fd00:2::100 变成 fd00:3::100

# 4) 非法输入应被拒绝
curl -s -X POST http://127.0.0.1:8000/api/v1/srv6/policies \
  -H 'content-type: application/json' \
  -d '{"id":"bad","name":"bad","src":"h1","dst":"h2","class_id":"voice",
       "segment_list":["fd00:9::1"],"mode":"encap","active":false,
       "encap_node":"r1"}'   # -> 422 SRV6_POLICY_UNKNOWN_SID
```

> `data/lab_state.json` 会被 CRUD 改写；想回到 seed 状态，停止 backend 后
> 删除该文件即可（`data/` 已 gitignore）。恢复后 `POST /api/v1/topology/apply`
> 或直接 start 会把 seed 配置推回 supervisor。

后端依赖用 `uv sync --inexact` 安装，避免删掉 venv 里已有的
`mininet` / `ipmininet`（它们是本地源码，不写进 `pyproject.toml`）。

## 5. 代码约定

### Python

- Python 3.12；类型标注；`ruff` + `pytest`；
- 不在路由里写业务逻辑；service 层可测试；
- 外部命令一律 `subprocess.run([...], check=True, capture_output=True)`；
- 禁止 `shell=True`；禁止把用户输入拼进命令；
- 日志用结构化字段（experiment_id、node、link、policy_id）；
- 异常转成统一 API 错误，不把 traceback 返回给前端。

### TypeScript / Vue

- `<script setup lang="ts">`；`strict: true`；
- API/WS 类型放 `src/types/`，与 `docs/ARCHITECTURE.md` 同步；
- Pinia store 按领域拆：`experiment`、`telemetry`、`selection`；
- ECharts 统一封装；组件卸载时 `dispose()`；
- 颜色从后端 `QoSClass.color` 取，前端不要另造一套 class 颜色；
- 动画只对 Top-N 链路；1 Hz 数据插值，不要每条边一个 `setInterval`。

### 数据/接口

- API 前缀 `/api/v1`；WebSocket `/ws`；
- 时间统一 Unix 毫秒；速率统一 Mbps；时延 ms；丢包 %；
- 改字段时同步：Pydantic 模型、TS 类型、`docs/ARCHITECTURE.md`。

## 6. 测试

```bash
# 后端
cd backend
uv run pytest
uv run ruff check .

# 前端
cd frontend
npm run type-check
npm run build
```

P1/P2 覆盖：

- 拓扑/策略/QoS 数据模型与跨对象校验；
- class/policy CRUD、持久化 round-trip、失败回滚；
- supervisor `apply` 的纯函数校验与固定命令构造
  （`netlab/supervisor/config.py`，不启动 Mininet）；
- `tc -s` 解析（固定文本样例）、DSCP→ip_tos 编码；
- WebSocket 快照序列化；
- 前端拓扑数据转换（节点/边/路径 → ECharts option）。

测试不会连接真实 supervisor：`backend/tests/conftest.py` 把
`MINIVISUAL_SOCKET` / `MINIVISUAL_STATE` 指到临时目录，避免误触正在运行的
root lab 或改写 `data/lab_state.json`。

## 7. 常见问题

### Mininet / FRR

- **`mn: command not found`**：本机 `mn` 在 `/usr/local/bin/mn`，先检查 `PATH`；
  不要直接 `apt install mininet` 覆盖 `/home/hdw/mininet` 的安装。
- **namespace 残留**：`ip netns list`；确认 VM 内无其他实验后，`sudo mn -c`。
- **`[ospfd] is not available in $PATH`**：apt 的 FRR daemon 在
  `/usr/lib/frr`；用 `sudo env PATH=/usr/lib/frr:$PATH ...` 启动 IPMininet。
- **`user(root) is not part of vty group specified(frrvty)`**：
  `sudo usermod -a -G frr,frrvty root`。
- **OSPF 不收敛、日志有 `failed to open ... /tmp/ospfd_r1.cfg: Permission denied`**：
  Ubuntu FRR AppArmor profile 拦住了 `/tmp`；按 3.1 把 `ospfd`/`ospf6d`
  设为 complain 模式，或添加最小 `/tmp` 放行规则。
- **FRR 启动失败**：检查 `zebra`/`isisd` 进程、`/etc/frr/daemons`、socket 权限；
  IPMininet mgmtd 配置要求 FRR >= 9（当前 apt 10.5.1，官方脚本固定 10.7.1）。
- **`tc_network` 示例 IPv4 OSPF 路由 inactive**：本机 FRR 10.5.1 实测该示例
  的 IPv4 OSPF 可能算出指向本机的 nexthop，导致 `ping` 不通；这不影响
  `tc` 本身的验证。QoS 用 `verify_p1.py`（OSPFv3）或主机-only 的
  `tc` 最小拓扑验证。
- **SRv6 不生效**：检查节点 netns 内 `seg6_enabled=1`、内核带 SRv6 模块；
  宿主机全局 `seg6_enabled=0` 不是问题。官方 SRv6 示例启动后要等 OSPFv3
  收敛（约 7–10 s），前几个 ping 失败是正常的。
- **带宽/时延不准**：不要把 HTB 整形和 netem 时延放在同一接口；
  参考 IPMininet `docs/tc.rst`，必要时在中间加 switch。

### Python / 环境

- **`python3` 是 3.14**：项目用 `uv` 的 3.12；在项目根目录用
  `sudo backend/.venv/bin/python`（绝对路径）。
- **`sudo` 找不到 venv 包**：用绝对路径 `sudo /path/to/backend/.venv/bin/python`；
  需要环境变量时用 `sudo -E`。
- **IPMininet 安装失败**：先确认 Python 3.12、FRR 版本、编译依赖；
  优先用 `references/` 本地源码 + `--no-deps`，不要在宿主机反复折腾。
- **venv 里 `import mininet` 失败**：3.3 没装；用
  `uv pip install -e ../references/mininet` 或 `uv pip install -e /home/hdw/mininet`。

### 前端 / API

- **WebSocket 连不上**：检查 Vite `proxy['/ws'].ws = true`，以及 FastAPI 路由。
- **CORS**：开发期走代理就不需要 CORS；直连时再加 allowlist。
- **页面卡顿**：减少动画链路数量、降低 ECharts 重绘频率、避免全量历史数据。

## 8. 参考项目拉取

```bash
./scripts/fetch-references.sh
```

会拉取到 `references/`：

- `references/mininet/`（BSD-3-Clause，mimi-net fork，装进 venv 用）
- `ipmininet/`（GPL-2.0，v1.3.1，只读参考 + 本地安装源）
- `rose-srv6-tutorial/`（Apache-2.0，master 快照）
- `maeto/`（Apache-2.0，main 快照，UI/QoS 设计参考）

脚本优先 `git clone --depth 1`；如果 GitHub git 连接被重置，会自动回退到
codeload tarball（tarball 不带 `.git`）。`references/` 已被 `.gitignore` 忽略，
不要修改、不要提交、不要在里面执行脚本。
详见 [`REFERENCES.md`](REFERENCES.md)。

**手动 ZIP 导入**（网页能下 ZIP、脚本拉不下来时）：

```bash
./scripts/import-reference.sh mininet ~/Downloads/mininet-master.zip
./scripts/import-reference.sh ipmininet ~/Downloads/ipmininet-1.3.1.zip
./scripts/import-reference.sh rose-srv6-tutorial ~/Downloads/rose-srv6-tutorial-master.zip
./scripts/import-reference.sh maeto ~/Downloads/Maeto-main.zip
```

下载地址：

- `https://github.com/mimi-net/mininet/archive/refs/heads/master.zip`
- `https://github.com/mimi-net/ipmininet/archive/refs/tags/v1.3.1.zip`
- `https://github.com/netgroup/rose-srv6-tutorial/archive/refs/heads/master.zip`
- `https://github.com/saphalpdyl/Maeto/archive/refs/heads/main.zip`

**环境自检**（只读，不改系统）：

```bash
./scripts/check-env.sh
```

## 9. 提交前检查

- [ ] 后端 `ruff check` + `pytest` 通过
- [ ] 前端 `type-check` + `build` 通过
- [ ] 没有把 root 命令暴露成任意 shell
- [ ] 没有新增常驻逐包抓取
- [ ] 新字段同步了 Pydantic / TS / 架构文档
- [ ] 没有修改或提交 `references/`
- [ ] 没有把 `.env`、密钥、实验数据提交
