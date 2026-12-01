# Mini-Visual — Claude Code 项目说明

## 项目是什么

Mininet SRv6 QoS 可视化平台（大创项目）。在 VM 内用 Mininet + IPMininet 搭建 SRv6 拓扑，
配置 QoS class（voice/streaming/bulk）与 SRv6 policy，采集链路/队列/路径指标，
用 Vue 3 + ECharts 在 Web 端展示拓扑流量、SRv6 路径、SID 和 SLA。

## 开始工作前

按顺序读：

1. `README.md` — 项目目标、技术栈、目录结构
2. `docs/ARCHITECTURE.md` — 组件边界、数据模型、API、遥测、前端设计
3. `docs/DEVELOPMENT.md` — 环境、前端选型、前后端分离、开发命令
4. `docs/REFERENCES.md` — 参考项目、许可证、拉取策略
5. `docs/ROADMAP.md` — 当前阶段和验收标准

**当前阶段：P2 策略与 QoS 可视化（代码完成 2026-12-01，VM 复验待做）**。
P1 的垂直切片（2026-11-26）已在 VM 验证；P2 增加了：
`qos_classes`/`srv6_policies` CRUD + `data/lab_state.json` 持久化/revision/回滚、
supervisor `apply`（运行中重建 HTB、DSCP flower、热更新 encap 路由）、
三条演示流 + 三个 HTB class、r3 备路径、前端 QoS/Paths 表单与
health/cost/path overlay。单元测试和 mock e2e 已通过；真实 VM 需要先停掉
当前 P1 supervisor，再用新代码重启，才能验证 P2 验收项。
`netlab/scripts/verify_p1.py` 仍是一次性 lab 自检，不是平台应用。

## 技术栈（已定）

- 仿真：Mininet 2.3.x + **IPMininet v1.3.1（mimi-net）** + FRR 10.5+/10.7 + Linux `seg6` + `tc`
- 后端：Python **3.12**、FastAPI、Pydantic v2、WebSocket、SQLite、uv
- 前端：**Vue 3 + Vite + TypeScript + Pinia + Vue Router + ECharts**；
  拓扑/路径编辑需要时再加 **AntV X6**
- 前后端分离：REST `/api/v1` + WebSocket `/ws`；开发期 Vite 代理，生产期同源
- 环境：Ubuntu 24.04/26.04 VM；Mininet 只放在 VM，不碰宿主机网络

前端选 Vue 而不是 React 的理由、以及 React 替代方案，见
`docs/DEVELOPMENT.md#1-前端选型与前后端分离`。如果用户明确说团队更熟 React，
可以改用 React + Vite + React Flow + ECharts，但不要无故切换。

**流量动画用 ECharts，拓扑编辑用 X6**；不要同时用 React Flow 和 X6，也不要让
X6 和 ECharts 共用同一块画布。React Flow 的优势是 React 原生 DX，不是功能更多；
当前团队用 Vue，不因 React Flow 切 React。

## 本机环境（2026-11-24 更新）

- **Mininet**：源码在 `/home/hdw/mininet`（git commit `119e717`，2.3.1b4），
  `mn` 在 `/usr/local/bin/mn`，`mnexec` 在 `/usr/bin/mnexec`。
  **不要迁移进项目，也不要重复安装/覆盖。**
- **系统 Python 3.14.4**；项目用 uv 的 **3.12.16**（`backend/.venv` 已建好）。
  系统 `mn` 用 3.14，项目拓扑脚本用 `backend/.venv/bin/python`。
- `backend/.venv` 已安装本地 Mininet（`references/mininet`）与 IPMininet v1.3.1；
  `import mininet/ipmininet`、`check_srv6_compatibility()` 通过。
- **FRR 10.5.1 已安装**（apt）；daemon 在 `/usr/lib/frr`，不在默认 `PATH`：
  启动 IPMininet 用 `sudo env PATH=/usr/lib/frr:$PATH ...`。
  `root` 需加入 `frr`/`frrvty` 组：`sudo usermod -a -G frr,frrvty root`。
  官方安装脚本固定 10.7.1，但**不要**跑 `ipmininet.install -a`（会重新 clone
  Mininet/FRR，可能覆盖现有安装）。
- **Ubuntu 26.04 AppArmor**：`ospfd`/`ospf6d` profile 拦截 IPMininet 写到 `/tmp`
  的配置/pid。实验 VM 内用 `sudo aa-complain /etc/apparmor.d/ospfd /etc/apparmor.d/ospf6d`，
  结束后 `sudo aa-enforce ...` 恢复。
- **`seg6_enabled = 0`（宿主机）**：IPMininet 会在每个节点 netns 内开启，
  不要改宿主机全局。
- 已跑通：官方 `ipv6_segment_routing` 示例；`netlab/scripts/verify_p1.py`
  输出 `srv6=PASS qos=PASS data=PASS`（OSPFv3 + 2-SID SRv6 + HTB）。
- `references/mininet/` 是 mimi-net/mininet（IPMininet v1.3.1 固定依赖）；
  也可用 `/home/hdw/mininet` 的官方版，二选一。
- 环境自检：`./scripts/check-env.sh`。
- 网络无法 clone 时：用 `./scripts/import-reference.sh <name> <zip>` 导入手动下载的 ZIP。

## 目录职责

```text
backend/app/api/         REST 路由（thin controllers）
backend/app/core/        配置、日志、异常、依赖注入
backend/app/models/      Pydantic 模型与持久化模型
backend/app/services/    实验编排、拓扑、SRv6 policy、QoS
backend/app/telemetry/   采集器、聚合器、历史查询
backend/app/agents/      Mininet supervisor / node agent 协议
backend/app/ws/          WebSocket hub
frontend/src/api/        REST/WS 客户端
frontend/src/components/ TopologyCanvas、LinkTable、ClassChart、PathInspector
frontend/src/views/      Overview、Topology、Paths、QoS、Experiments、Events
frontend/src/stores/     Pinia stores
frontend/src/types/      与后端模型对应的 TS 类型
netlab/topologies/      IPTopo 定义
netlab/configs/         FRR / tc / SRv6 模板
netlab/scripts/         启动、清理、验证脚本
docs/                    架构、开发、参考、路线图
references/              只读参考项目（gitignored）
```

## 常用命令（脚手架完成后）

```bash
# 参考项目（只读）
./scripts/fetch-references.sh

# 后端（终端 A）
cd backend
uv sync --inexact
.venv/bin/python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
.venv/bin/python -m pytest
.venv/bin/ruff check app tests ../netlab

# 前端（终端 B）
cd frontend
npm install
npm run dev          # http://127.0.0.1:5173
npm run build
npm run type-check

# Mininet（VM 内、root；回到项目根目录执行）
cd ..
sudo backend/.venv/bin/python netlab/scripts/run_topology.py \
  --topology netlab/topologies/lab_basic.py
```

## 编码约定

- Python 3.12；类型标注；优先标准库 + 少量依赖；Ruff + pytest。
- 所有外部命令用参数列表（`subprocess.run([...])`），不要拼 shell 字符串；
  不把用户输入直接拼进 `tc`/`ip` 命令。
- FastAPI：Pydantic v2；路由按资源拆分；统一 `/api/v1`；错误用统一 JSON。
- 前端：Vue 3 `<script setup lang="ts">`；TypeScript strict；Pinia；
  ECharts 只封装一次；不要引入重型 UI 框架除非确有需要。
- 数据模型以 `docs/ARCHITECTURE.md` 为准；改模型时同步后端 Pydantic、前端 TS、
  文档三处。
- **不要新建名为 `mininet/` 的顶层目录**：它会与 `import mininet` 冲突，
  在项目根目录运行时会遮蔽真正的 Mininet 包。项目目录用 `netlab/`。
- 遥测：1 Hz 聚合快照；单位统一（Mbps、ms、%）；计数器要处理回绕/重置。
- 前端动画：1 Hz 数据在客户端插值；只动画 Top-N 活跃链路；不要为每条边建定时器。
- API/WS 契约变更时更新 `docs/ARCHITECTURE.md` 和 `frontend/src/types/`。

## 安全红线

- `Mininet`、`tc`、`ip -6 route ... seg6`、FRR 都需要 root。
  **只在专用 VM 内执行**；不要在本机宿主机跑会改路由/网卡的命令。
- 不要执行 `sudo mn -c`、`ip netns del`、`tc qdisc del dev ...` 之类的清理命令，
  除非用户明确同意并确认目标环境是 VM。
- 不要修改宿主机 `/etc/network`、`/etc/hosts`、默认路由。
- 后端默认绑定 `127.0.0.1`；不要把 root 控制接口暴露到公网。
  大创阶段不做认证，但也不要把它变成远程 root shell。
- 所有节点命令走 allowlist（tc/ip/iperf3/ping 等），不要提供任意 shell 执行端点。
- `references/` 只读：不修改、不执行、不提交；复制代码前先看许可证。
- IPMininet 是 GPL-2.0：以依赖方式使用，不要把它的代码复制进本项目。

## 参考项目怎么用

- **IPMininet**：运行时依赖，不 vendor；看 `ipmininet/srv6.py`、`docs/tc.rst`。
- **ROSE rose-srv6-tutorial**：看 FRR IS-IS/nodeconf/Node Manager 集成；
  不要直接套它的 shell 配置，优先用 IPMininet 的 Python API。
- **Maeto**：只看设计（`Maeto.design.md`、`topology.js`、截图）；
  Go/Elixir/Containerlab，不是 Mininet，不要移植。
- **MiniNAM fork**：只作为本地演示/调试，不进平台架构。
- **SDN_Topology_Visualizer**：只作为 UI 功能参考，不作为基座。

## 不要做

- 不要加认证/多租户/权限系统（大创阶段明确不做）。
- 不要引入 Docker/Kubernetes/微服务/NATS/Kafka。
- 不要实现完整 PCE/PCEP/BGP-LS/SRv6-PM eBPF；先做“按 class 权重选路 + 阈值重路由”。
- 不要常驻 tcpdump/scapy 逐包抓取；主视图用聚合计数，包级按需。
- 不要把 Maeto/ROSE 整仓搬进来；不要为了“像 Maeto”重写前端框架。
- 不要提前做“大而全”的抽象；先跑通一条实验闭环。

## 工作方式

- 先读文档，再改代码；改架构/数据模型先更新文档。
- 小步提交、小步验证；每个阶段以“能演示的闭环”为验收。
- 涉及 root/网络/清理的操作，先向用户确认。
- 当前优先事项：P2 的 VM 复验（见 `docs/ROADMAP.md` P2 记录）：
  重启 P2 supervisor 后验证 DSCP 分类、live HTB apply、r3 备路径、
  Activate 切换、页面曲线与 `tc -s` 同步；然后进入 P3。
- P2 状态文件：`data/lab_state.json`（gitignored，`MINIVISUAL_STATE` 可覆盖）；
  base JSON 仍是 nodes/links/traffic 的 seed。
- supervisor 新命令 `apply` 只接受 `revision` + `qos_classes` +
  `srv6_policies`，不接受设备名；失败会回滚旧配置。
- 测试把 `MINIVISUAL_SOCKET`/`MINIVISUAL_STATE` 指到临时目录，不要连真实 lab。
