# Mini-Visual

**Mininet SRv6 QoS 可视化平台**（大创项目）

> 在 Mininet/IPMininet 上构建 SRv6 网络，配置 QoS class 与 SRv6 policy，
> 实时采集链路、队列和路径指标，并在 Web 端以拓扑、路径和时序图展示。

---

## 当前状态

**P1（垂直切片，2026-11-26 已在 VM 验证）**：4 路由器 + 2 主机的 lab、
OSPFv3 underlay、SRv6 policy、HTB voice、1 Hz 采集和 Web 闭环。

**P2（策略与 QoS 可视化，2026-12-01 代码完成）**：

- `netlab/topologies/lab_basic.json` 仍是拓扑/演示流量的 seed；
  `qos_classes` / `srv6_policies` 的 CRUD 持久化到 `data/lab_state.json`
  （`MINIVISUAL_STATE` 可覆盖），带 revision 和失败回滚。
- 三个 QoS class：voice（EF，5:10）、streaming（AF41，5:20）、bulk（BE，5:30）；
  三条 iperf3 UDP 流（4/8/12 Mbps，`--dscp` 46/34/0）合计 24 Mbps 进入
  10 Mbps 接入链路，制造拥塞；`tc flower ip_tos` 按 DSCP 分类。
- 两条 SRv6 policy：`voice-primary`（r2→r4）和 `voice-backup`（r3→r4，
  新增 r3 SID `fd00:3::100`）；Activate 会原子撤销同 dst 的竞争 policy。
- supervisor 新增 `apply` 命令：运行中重建 HTB、热更新 encap 路由；
  失败时回滚旧配置。backend 启动/start/CRUD 都会同步 revision。
- backend 新增 `/qos/classes`、`/srv6/policies` CRUD、`/topology/apply`、
  `/topology/supervisor` 回读；非法节点/SID、越界带宽、share 超 1、删除
  被引用 class 都会被拒绝。
- frontend 新增 QoS/Paths 编辑表单、Topology 的 health/cost/path overlay、
  多 class 吞吐/backlog 曲线、链路表逐 class 指标。
- 已验证：ruff、24 个后端测试、前端 type-check/build/vitest、mock supervisor
  隔离 e2e（CRUD → 启动同步 → 快照 → 回读）。
- **待真实 VM 复验**：当前 supervisor 是 P1 进程，需要先 stop 再用 P2 代码
  重启，才能验证 DSCP 分类、live HTB apply、r3 备路径和 Activate 切换。
  步骤见 [`docs/ROADMAP.md`](docs/ROADMAP.md) P2 记录与
  [`docs/DEVELOPMENT.md §4.4`](docs/DEVELOPMENT.md#44-p2-端到端启动与复验)。

P0 环境（Python 3.12.16、Mininet 2.3.1b4、IPMininet v1.3.1、FRR 10.5.1）
保持不变；Ubuntu 26.04 的 AppArmor 处理见
[`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md#31-系统包与-frr)。
无 root 开发前端可用 `netlab/scripts/mock_supervisor.py`（已支持 `apply`）。

下一步按 [`docs/ROADMAP.md`](docs/ROADMAP.md)：VM 复验 P2 验收项，然后进入
P3（流量动画、拥塞→越界→重路由场景、历史回放）。

## 目标与非目标

### 目标

- 用 Mininet + IPMininet 搭建可复现的 SRv6 实验拓扑；
- 定义 QoS class（voice / streaming / bulk）、DSCP 分类、HTB 队列和带宽约束；
- 定义 SRv6 policy（segment list、encap/inline），把业务流引导到不同路径；
- 采集每链路、每 class、每路径的吞吐/队列/丢包/时延/抖动；
- 在 Web 拓扑上展示链路流量、SRv6 路径、SID、QoS class 和 SLA 越界事件；
- 支持一次完整实验：启动拓扑 → 打流 → 观察 → 触发重路由 → 对比结果。

### 非目标（大创阶段明确不做）

- 生产级认证/多租户/权限系统（本地 VM 演示，绑定 127.0.0.1）；
- 完整 PCE / PCEP / BGP-LS / SRv6-PM eBPF；
- 微服务、Kubernetes、消息队列（除非后期确有需要）；
- 持续逐包抓取和全量包级动画；
- 直接复用 Maeto/ROSE 的完整代码栈。

## 核心功能

1. **拓扑管理**：8–12 个节点，路由器 + 主机/数据中心，链路带宽/时延/丢包。
2. **SRv6 策略**：源/目的、segment list、encap/inline、按 class 绑定。
3. **QoS 管理**：DSCP → class → HTB queue，带宽份额、优先级、队列参数。
4. **实时遥测**：1 Hz 采集 `tc -s`、接口计数、iperf3 结果；WebSocket 推送。
5. **可视化**：
   - 拓扑边宽/颜色 = 利用率，流动粒子 = 吞吐；
   - 选中 policy 后高亮 SRv6 路径，显示 SID 列表和逐段指标；
   - 每链路/每 class 的吞吐、队列、丢包、时延/抖动时序图；
   - 事件时间线：拥塞、SLA 越界、重路由、链路 down。
6. **实验与回放**：启动/停止、快照、历史数据回放。

## 架构

```text
┌─────────────────────────────────────────────────────────────┐
│ Browser                                                     │
│ Vue 3 + Vite + TypeScript                                   │
│ ECharts（拓扑/流动线/时序图） + 可选 AntV X6（拓扑/路径编辑） │
└──────────────────────────┬──────────────────────────────────┘
                           │ REST /api/v1 + WebSocket /ws
┌──────────────────────────▼──────────────────────────────────┐
│ FastAPI backend（非 root）                                  │
│  ├─ Experiment Orchestrator：启动/停止/清理                  │
│  ├─ Topology / SRv6 Policy Manager                          │
│  ├─ QoS Manager：class / DSCP / HTB                         │
│  ├─ Telemetry Aggregator：快照、历史、事件                   │
│  └─ SQLite：实验、策略、时序、事件                           │
└──────────────────────────┬──────────────────────────────────┘
                           │ Unix socket / localhost HTTP
┌──────────────────────────▼──────────────────────────────────┐
│ Mininet supervisor（root，独立进程）                         │
│  ├─ IPMininet v1.3.1 拓扑                                   │
│  ├─ FRR + Linux seg6 + tc/HTB/netem                         │
│  └─ Node agent：每个 netns 内采集/执行 tc、ip、iperf3        │
└─────────────────────────────────────────────────────────────┘
```

**关键边界**：Mininet、FRR、`tc`、`ip -6 route ... seg6` 都需要 root；Web 后端不应以 root
直接暴露。用一个独立的 supervisor 进程持有这些能力，FastAPI 只通过受控接口调用。

## 技术栈

| 层 | 选型 | 说明 |
|---|---|---|
| 仿真 | Mininet 2.3.x + IPMininet v1.3.1（mimi-net） | Python 3.12、FRR 10.5+/10.7、Linux `seg6` |
| QoS | `tc` HTB/HFSC + netem + DSCP | 每 class 队列、带宽、时延/丢包 |
| 后端 | Python 3.12、FastAPI、Pydantic v2、WebSocket、SQLite、uv | REST + WS，单服务，不做微服务 |
| 前端 | **Vue 3 + Vite + TypeScript**、Pinia、Vue Router、ECharts | 大屏/仪表盘型 SPA；X6 只用于编辑 |
| 开发环境 | Ubuntu 24.04/26.04 VM、Node 20+、npm | Mininet 放 VM，不碰宿主机网络 |

> **前端结论：推荐 Vue 3；前后端分离。** 流量动画用 ECharts，拓扑编辑用 X6；
> 不因为 React Flow 切 React。理由见
> [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md#1-前端选型与前后端分离)。

> **本机现状**：Mininet 源码在 `/home/hdw/mininet`（2.3.1b4），不要迁移进项目；
> `backend/.venv` 是 Python 3.12.16，已装本地 Mininet + IPMininet v1.3.1；
> **FRR 10.5.1 已安装**。宿主机 `seg6_enabled=0` 不影响实验（IPMininet 在
> 节点 netns 内开启）。先跑 `./scripts/check-env.sh`，再按
> [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) 的 3.1 处理 AppArmor/PATH/组。

## 目录结构

```text
mini-visual/
├── README.md                 # 本文件
├── CLAUDE.md                 # 指向 .claude/CLAUDE.md 的短入口
├── .claude/CLAUDE.md         # Claude Code 项目说明
├── .python-version           # 3.12（IPMininet v1.3.1 要求）
├── .gitignore
├── docs/
│   ├── ARCHITECTURE.md       # 架构、数据模型、API、遥测、前端设计
│   ├── DEVELOPMENT.md        # 环境、前端选型、开发流程、排错
│   ├── REFERENCES.md         # 参考项目、许可证、拉取策略
│   └── ROADMAP.md            # 大创阶段计划与验收标准
├── backend/
│   ├── CLAUDE.md             # 后端 Claude Code 规则
│   ├── README.md
│   ├── app/
│   │   ├── api/              # REST 路由
│   │   ├── core/             # 配置、日志、异常
│   │   ├── models/           # Pydantic / 持久化模型
│   │   ├── services/         # 实验、拓扑、SRv6、QoS
│   │   ├── telemetry/        # 采集、聚合、历史
│   │   ├── agents/           # node agent / supervisor 协议
│   │   └── ws/               # WebSocket hub
│   └── tests/
├── frontend/
│   ├── CLAUDE.md             # 前端 Claude Code 规则
│   ├── README.md
│   └── src/
│       ├── api/              # REST / WS 客户端
│       ├── components/       # TopologyCanvas、LinkTable、ClassChart...
│       ├── views/            # Overview、Topology、Paths、QoS、Experiments
│       ├── stores/           # Pinia
│       ├── types/            # 与后端数据模型对应的 TS 类型
│       └── utils/
├── netlab/
│   ├── CLAUDE.md             # Mininet 安全规则
│   ├── README.md
│   ├── topologies/           # IPTopo 定义
│   ├── configs/              # FRR / tc / SRv6 模板
│   └── scripts/              # 启动、清理、验证脚本
├── scripts/
│   ├── check-env.sh          # 只读环境自检
│   ├── fetch-references.sh   # 拉取只读参考项目到 references/
│   └── import-reference.sh   # 手动导入 GitHub ZIP 到 references/
├── references/               # 只读参考项目（gitignored）
├── data/                     # SQLite / 实验输出（gitignored）
└── tests/                    # 跨层集成测试
```

## 快速开始（P1 已在 VM 内验证）

```bash
# 0) 环境自检（只读，不改系统）
./scripts/check-env.sh

# 1) 拉取只读参考项目（可选，不影响运行）
./scripts/fetch-references.sh

# 2) 后端（VM 内，终端 A；--inexact 保留 venv 里的 mininet/ipmininet）
cd backend
uv sync --inexact
.venv/bin/python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# 3) 前端（终端 B）
cd frontend
npm install
npm run dev          # http://127.0.0.1:5173，Vite 代理 /api 和 /ws 到 :8000

# 4) Mininet supervisor（VM 内，root；在项目根目录，终端 C）
sudo env PATH=/usr/lib/frr:$PATH \
  backend/.venv/bin/python netlab/scripts/run_topology.py

# 5) 停止并清理
backend/.venv/bin/python netlab/scripts/stop_topology.py
```

Ubuntu 26.04 需先把 `ospfd`/`ospf6d` 设为 AppArmor complain（结束后恢复）。
完整环境步骤、版本约束和常见坑见 [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md)，
无 root 时用 `netlab/scripts/mock_supervisor.py` 开发前端。

## 设计原则

- **拓扑是主工作区**：不是 KPI 卡片堆砌，而是“遥测 → QoS/路径决策 → 数据面 → 观测结果”的可追溯链路。
- **聚合优先，包级按需**：主视图用计数器聚合，不常驻 tcpdump；包级只用于单路径排障/演示。
- **前后端分离**：REST 管 CRUD，WebSocket 管实时遥测；开发期 Vite 代理，生产期同源静态托管。
- **单服务、单 VM**：大创阶段拒绝微服务和过度抽象；先跑通垂直切片。
- **参考项目只读**：`references/` 不参与构建，不复制 GPL 代码到本项目。
- **安全默认**：服务绑定 127.0.0.1/VM 内网，不把 root 控制接口暴露到公网。

## 文档索引

- [架构与数据模型](docs/ARCHITECTURE.md)
- [开发环境与流程](docs/DEVELOPMENT.md)
- [参考项目与许可证](docs/REFERENCES.md)
- [阶段计划](docs/ROADMAP.md)
- [Claude Code 说明](.claude/CLAUDE.md)

## 参考项目

| 项目 | 用途 | 许可证 |
|---|---|---|
| [IPMininet (mimi-net)](https://github.com/mimi-net/ipmininet) | Mininet + SRv6 + tc 底座 | GPL-2.0 |
| [ROSE SRv6 Tutorial](https://github.com/netgroup/rose-srv6-tutorial) | FRR IS-IS + SRv6 + controller 参考 | Apache-2.0 |
| [Maeto](https://github.com/saphalpdyl/Maeto) | SRv6 SD-WAN 的 QoS/PCE/UI 设计参考 | Apache-2.0 |
| [AntV X6](https://github.com/antvis/X6) | 拓扑/路径图（可选） | MIT |
| [Apache ECharts](https://github.com/apache/echarts) | 动画拓扑与时序图 | Apache-2.0 |

## License

本项目许可证待定（TBD）。参考项目许可证不同，复制代码前请先看
[`docs/REFERENCES.md`](docs/REFERENCES.md)。在许可证确定前，默认按“内部教学/科研使用”处理。
