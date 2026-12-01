# 架构设计

> 目标：在 Mininet/IPMininet 的 SRv6 实验网络上，配置 QoS 与 SRv6 路径，
> 采集可解释的遥测数据，并在 Web 端展示“拓扑—路径—队列—SLA”的因果关系。

## 1. 约束与非目标

### 约束

- Mininet、FRR、`tc`、`ip -6 route ... seg6` 需要 root；Web 后端不应以 root 直接暴露。
- 运行环境是 Linux VM（Ubuntu 24.04/26.04），内核需要 SRv6（`seg6`）支持。
- IPMininet v1.3.1 要求 Python 3.12+、FRR >= 9（官方 installer 固定 10.7.1）；
  本项目固定 Python 3.12，优先用 apt FRR 10.5.1，必要时源码编译 10.7.1。
- 大创阶段以“可演示、可复现”为优先，不做生产级高可用。

### 非目标

- 完整 PCE/PCEP/BGP-LS、SRv6-PM eBPF、实时流分类硬件卸载。
- 多租户、认证、计费、审计。
- 持续逐包捕获与全量包级动画。
- 微服务/Kubernetes/NATS/Kafka。

## 2. 系统上下文

```text
┌──────────────────────────────────────────────────────────────┐
│ Browser                                                      │
│ Vue 3 + Vite + TS                                            │
│  ├─ ECharts：拓扑、流动线、时序图                            │
│  ├─ 可选 AntV X6：拓扑/路径编辑                              │
│  └─ Pinia：实验、遥测、选择状态                               │
└───────────────────────┬──────────────────────────────────────┘
                        │ REST /api/v1  +  WS /ws/telemetry
┌───────────────────────▼──────────────────────────────────────┐
│ FastAPI backend（非 root）                                   │
│  ├─ api/          路由：experiments、topology、srv6、qos      │
│  ├─ services/     业务编排、校验、策略模型                    │
│  ├─ telemetry/    快照聚合、历史、事件                        │
│  ├─ agents/       supervisor 客户端 / 协议                    │
│  └─ ws/           WebSocket hub（按 experiment 广播）          │
│                                                              │
│  SQLite：experiments、policies、classes、history、events      │
└───────────────────────┬──────────────────────────────────────┘
                        │ UNIX socket（推荐）/ 127.0.0.1 HTTP
┌───────────────────────▼──────────────────────────────────────┐
│ Mininet supervisor（root，独立进程）                          │
│  ├─ IPNet / IPTopo 生命周期                                   │
│  ├─ FRR、Linux seg6、tc/HTB/netem                             │
│  ├─ 采集：tc -s、接口计数、iperf3、tcpdump（按需）            │
│  └─ node agent：每个 netns 内的受限命令执行器                 │
└──────────────────────────────────────────────────────────────┘
```

### 2.1 为什么拆 supervisor

- **权限**：Mininet 和 tc 必须 root；FastAPI 作为普通用户运行，减少暴露面。
- **生命周期**：Mininet 是长生命周期进程，涉及信号、namespace、FRR 子进程清理；
  放在独立进程里更容易做 start/stop/cleanup。
- **可替换**：以后换成 Containerlab/真实设备时，backend 的 API 不变，只替换 supervisor。

### 2.2 P1 的简化

P1 不要求每个 namespace 跑常驻 agent。supervisor 可以直接用
`node.cmd()` / `node.popen()` 执行受限命令，并把结果聚合后通过 socket 返回。
P2 再把“每节点采集”抽成 `NodeAgent` 类，仍然由 supervisor 托管，不引入额外守护进程。

## 3. 数据模型

> 以后端 Pydantic 模型为准；前端 `src/types/` 保持同构。
> 所有 ID 使用短字符串；所有时间使用 Unix 毫秒或 ISO 8601（二选一，全局统一）。

### 3.1 拓扑

```python
class Node(BaseModel):
    id: str                      # r1, h1, dc1
    kind: Literal["router", "host", "dc"]
    mgmt_ip: IPv6Address | None = None
    sids: list[IPv6Address] = [] # locator / End / End.X 等
    role: str | None = None      # 可选：pe/ce/dc
    x: float | None = None       # 前端布局提示（非物理坐标）
    y: float | None = None

class Link(BaseModel):
    id: str                      # r1-r2
    src: str
    dst: str
    capacity_mbps: float
    delay_ms: float = 0
    jitter_ms: float = 0
    loss_pct: float = 0
    cost: int = 1                # P2 overlay 用；不改 OSPF cost
    # 可扩展：parallel links、SRLG

class Topology(BaseModel):
    id: str
    name: str
    nodes: list[Node]
    links: list[Link]
```

### 3.2 QoS

```python
class QueueParams(BaseModel):
    kind: Literal["htb", "hfsc", "tbf"] = "htb"
    rate_mbps: float | None = None
    ceil_mbps: float | None = None
    burst: str | None = None
    priority: int = 0
    quantum: int | None = None

class QoSClass(BaseModel):
    id: str                      # voice / streaming / bulk
    name: str
    dscp: list[int]              # 例如 voice=46(EF), streaming=34(AF41), bulk=0
    priority: int                # 数字越小越优先（与 HTB prio 一致）
    bandwidth_share: float       # 0..1；所有 class 之和 <= 1
    queue: QueueParams
    color: str                   # 前端图例颜色
    tc_classid: str | None = None  # 运行期 HTB classid，如 5:10

class QoSAttachment(BaseModel):
    node: str                    # h1
    link_id: str                 # h1-r1
    ifname: str                  # h1-eth0
    parent: str                  # 5:1（Mininet 的 HTB root class）
```

P2 的校验（后端 + supervisor 各做一遍，supervisor 不信任输入）：

- `id`：`^[a-z][a-z0-9_-]{0,31}$`；`dscp` 0..63 且同一 class 内不重复；
  不同 class 的 DSCP 不能冲突。
- `queue.kind` 只支持 `htb`；`rate_mbps > 0`、`rate <= ceil`、
  `rate/ceil <= qos_attachment` 链路容量。
- `bandwidth_share` 总和 <= 1.0。
- `tc_classid` 由后端自动分配（`5:10`、`5:20`…），同一 root handle 内唯一，
  不允许 `5:0`/`5:1`。
- 被 SRv6 policy 引用的 class 不能删除（409）。

### 3.3 SRv6 策略

```python
class SRv6Policy(BaseModel):
    id: str
    name: str
    src: str                     # 源节点/主机 ID
    dst: str                     # 目的节点/主机 ID
    class_id: str                # 绑定 QoS class
    segment_list: list[IPv6Address]  # 1..16，相邻不重复
    mode: Literal["encap", "inline"] = "encap"
    active: bool = True
    encap_node: str | None       # PE；缺省取 src 的相邻路由器
    # 可扩展：BSID、候选路径、权重、hold-down
```

P2 语义：

- `src`/`dst`/`encap_node` 必须存在；`encap_node` 必须是 router；
- `segment_list` 的 SID 必须属于某个节点的 `sids`；
- 同一 `(encap_node, dst)` 同时最多一条 active policy；
- `POST /srv6/policies/{id}/activate {"active": true}` 会**原子撤销**同一
  `(encap_node, dst)` 上的竞争 policy，再安装新的 encap 路由；不需要先手动
  停用主路径。UI 的 Activate 按钮就是这个语义。

### 3.4 遥测

```python
class LinkStats(BaseModel):
    link_id: str
    rx_mbps: float
    tx_mbps: float
    utilization: float           # 0..1，取 rx/tx 较大值 / capacity
    errors: int = 0

class ClassStats(BaseModel):
    link_id: str
    class_id: str
    tx_mbps: float
    packets: int
    drops: int
    overlimits: int
    backlog_bytes: int

class PathStats(BaseModel):
    policy_id: str
    latency_ms: float | None
    jitter_ms: float | None
    loss_pct: float | None
    observed_segments: list[IPv6Address] | None
    status: Literal["ok", "degraded", "down", "unknown"]

class Event(BaseModel):
    id: str
    ts: int
    type: Literal[
        "link_down", "link_up", "congestion", "sla_violation",
        "policy_changed", "experiment_started", "experiment_stopped",
        "collector_error",
    ]
    severity: Literal["info", "warning", "critical"]
    entity: str                  # link id / policy id / node id
    message: str

class TelemetrySnapshot(BaseModel):
    experiment_id: str
    ts: int
    links: list[LinkStats]
    classes: list[ClassStats]
    paths: list[PathStats]
    events: list[Event]
```

### 3.5 P2 lab topology（lab-basic）

拓扑与演示流量的基础元数据仍在 `netlab/topologies/lab_basic.json`；
`lab_basic.py` 只负责把它翻译成 IPMininet 对象。P2 的 CRUD 只改
`qos_classes` / `srv6_policies`，这两部分持久化到 `data/lab_state.json`
（`MINIVISUAL_STATE` 可覆盖）。backend 是写入方，supervisor 通过 `apply`
命令接收同一份配置并回读 revision；base JSON 始终是 seed。

```text
h1 -- r1 -- r2 -- r4 -- h2
       \    /
        r3
```

- 4 路由器 + 2 主机；`h1-r1` 为 10 Mbps 接入链路，其余 100 Mbps；
  `cost` 10/20 只用于前端 cost overlay，不改 OSPF cost；
- OSPFv3 提供 underlay 可达性；
- SRv6 SID：r2 `fd00:2::100`（End.X→r4）、r3 `fd00:3::100`（End.X→r4）、
  r4 `fd00:4::100`（End.DX6→h2）；r3 的 locator `fd00:3::/64` 为 P2 新增，
  用于备路径；
- policies：
  - `voice-primary`（active）：`h1 → [fd00:2::100, fd00:4::100] → h2`；
  - `voice-backup`（inactive）：`h1 → [fd00:3::100, fd00:4::100] → h2`；
- 三个 QoS class（HTB on h1-eth0，parent `5:1`）：

  | class | DSCP | HTB | rate/ceil | share | color |
  |---|---|---|---|---|---|
  | voice | 46 (EF) | 5:10 | 4 / 10 Mbps | 0.4 | `#3ecf8e` |
  | streaming | 34 (AF41) | 5:20 | 3 / 10 Mbps | 0.3 | `#60a5fa` |
  | bulk | 0 (BE) | 5:30 | 3 / 10 Mbps | 0.3 | `#f59e0b` |

- 演示流量（iperf3 UDP，`--dscp` 由绑定 class 决定）：

  | flow | 端口 | offered | 包长 | class |
  |---|---|---|---|---|
  | h1→h2 | 5004 | 4 Mbps | 1000 B | voice |
  | h1→h2 | 5005 | 8 Mbps | 1200 B | streaming |
  | h1→h2 | 5006 | 12 Mbps | 1200 B | bulk |

  合计 24 Mbps 进入 10 Mbps 接入链路 → 必然拥塞，QoS 效果才可见。
- 分类在 P2 改为 **DSCP 字段**：iperf3 `--dscp` 打 Traffic Class，
  supervisor 用 `tc flower ip_tos <dscp<<2>/0xfc` 分到 HTB leaf；
  UDP 端口只用于起三条独立 iperf3 流。
- 链路顺序固定为 `r4-h2, r2-r4, r1-r2, h1-r1, r1-r3, r3-r4`，因为
  IPMininet 的 SRv6 helper 使用节点的第一个接口作为出接口。

## 4. API 与 WebSocket

### 4.1 REST

统一前缀 `/api/v1`，返回 JSON；错误格式：

```json
{"error": {"code": "POLICY_NOT_FOUND", "message": "..."}}
```

| 方法 | 路径 | 作用 |
|---|---|---|
| GET | `/health` | 健康检查 |
| GET | `/topology` | 当前拓扑（节点、链路、classes、policies、revision） |
| POST | `/topology/apply` | 把持久化配置推送到 supervisor（手动 re-apply） |
| GET | `/topology/supervisor` | 读取 supervisor 内存中的配置（apply 回读/排障） |
| POST | `/experiments` | 创建实验（拓扑 + classes + policies） |
| GET | `/experiments` | 实验列表 |
| GET | `/experiments/{id}` | 实验详情/状态 |
| POST | `/experiments/{id}/start` | 启动 Mininet 与采集（先 apply 当前配置） |
| POST | `/experiments/{id}/stop` | 停止并清理 |
| GET | `/qos/classes` | 列出 QoS class |
| POST | `/qos/classes` | 创建 class（201；非法 422，重复 409） |
| GET/PUT/DELETE | `/qos/classes/{id}` | 读取/更新/删除 class |
| GET | `/srv6/policies` | 列出 SRv6 policy |
| POST | `/srv6/policies` | 创建 policy（201） |
| GET/PUT/DELETE | `/srv6/policies/{id}` | 读取/更新/删除 policy |
| POST | `/srv6/policies/{id}/activate` | `{"active": true\|false}`；激活时原子切换同 dst 的竞争 policy |
| GET | `/telemetry/snapshot?experiment_id=` | 最新快照 |
| GET | `/telemetry/history?experiment_id=&from=&to=` | 历史（降采样，P3） |
| GET | `/events?experiment_id=` | 事件列表 |

CRUD 事务语义：

1. 后端先做跨字段/跨对象校验（不合法直接 422/409，不落盘）；
2. 写入内存 + `data/lab_state.json`（原子替换），revision + 1；
3. supervisor 可用时调用 `apply`；supervisor 拒绝时回滚到操作前的
   classes/policies/revision 并返回 503；
4. supervisor 离线时只持久化，返回成功并在事件里标记
   `persisted only`；下次 start 或 `POST /topology/apply` 再推送。

`POST /topology/apply` 返回：

```json
{"applied": true, "revision": 4, "supervisor_revision": 4,
 "detail": "applied to supervisor"}
```

### 4.2 WebSocket

`WS /ws/telemetry?experiment_id=<id>`

服务端 1 Hz 推送；客户端断线重连并拉取 `/telemetry/snapshot` 补齐。

连接建立后先发一条状态消息，再开始推送遥测：

```json
{"type": "status", "supervisor": {"available": true, "running": true,
 "experiment_id": "exp-lab-basic", "uptime_s": 12.4, "error": null,
 "traffic": true}}
```

**为什么不用 SSE**：当前快照和事件可以共用一个连接，未来还要客户端→服务端
（订阅/暂停/切换 experiment）的控制消息；FastAPI 原生支持 WS。SSE 的优点是
浏览器自动重连和 `Last-Event-ID`，但只适合单向推送。决策见 ADR-008。

```json
{
  "type": "telemetry",
  "experiment_id": "exp-001",
  "ts": 1760000000000,
  "links": [
    {"link_id": "r1-r2", "rx_mbps": 42.3, "tx_mbps": 38.1,
     "utilization": 0.42, "errors": 0}
  ],
  "classes": [
    {"link_id": "r1-r2", "class_id": "voice", "tx_mbps": 2.1,
     "packets": 1720, "drops": 0, "overlimits": 0, "backlog_bytes": 0}
  ],
  "paths": [
    {"policy_id": "voice-primary",
     "latency_ms": 12.4, "jitter_ms": 1.1, "loss_pct": 0.0,
     "observed_segments": ["fc00::1", "fc00::2"], "status": "ok"}
  ],
  "events": []
}
```

事件也可以走同一 WS：

```json
{"type": "event", "event": {"id": "ev-1", "ts": 1760000000000,
 "type": "sla_violation", "severity": "critical",
 "entity": "voice-primary", "message": "latency 38ms > 20ms"}}
```

### 4.3 Supervisor IPC（P1/P2）

backend 不以 root 运行；supervisor 以 root 启动，通过 **UNIX socket JSON Lines**
接受受限指令。默认 `data/supervisor.sock`，可用 `MINIVISUAL_SOCKET` 覆盖。

请求：`{"id": "<uuid>", "cmd": "<command>", "params": {...}}\n`

| cmd | 作用 |
|---|---|
| `status` | `{running, experiment_id, uptime_s, error}` |
| `topology` | 当前内存中的拓扑元数据（nodes/links/classes/policies/revision） |
| `start` | 构建 IPNet、配置 HTB/SRv6、等待 OSPFv3、启动演示流量与 1 Hz 采集 |
| `stop` | 停止流量/采集并 `net.stop()`，清理 namespace 与 FRR |
| `apply` | `{revision, qos_classes, srv6_policies}`：校验并热更新 HTB/SRv6 |
| `snapshot` | 最近一次 `TelemetrySnapshot`（无则 `null`） |
| `shutdown` | 停止实验并退出 supervisor |

`apply` 的实现（`netlab/supervisor/config.py` + `lab.py`）：

- 只接受 `qos_classes` / `srv6_policies` 两个列表，**不接受设备名、
  interface 名或 shell 字符串**；attachment 固定来自 supervisor 自己的元数据；
- class：验证 id/DSCP/rate/ceil/HTB classid，构造固定参数列表；
- policy：验证节点、encap router、IPv6 SID、`(encap_node,dst)` 唯一 active；
- 运行中：先删旧 filter + leaf qdisc/class，再按 class 重建 HTB 树并用
  `tc flower ip_tos` 按 DSCP 分类；policy 用
  `ip -6 route replace … encap seg6 mode … segs … metric 1 dev …`；
- 未运行：只更新内存元数据，下一次 `start` 生效；
- 任一步失败：回滚旧 classes/policies（重建旧 HTB/路由）并返回
  `APPLY_FAILED`，backend 收到后回滚持久化状态；
- 成功后回读 `revision`，backend 可对比 `supervisor_revision`。

响应：`{"id": "...", "ok": true, "result": {...}}` 或
`{"id": "...", "ok": false, "error": {"code": "...", "message": "..."}}`。

约束：

- socket 属主设为 `SUDO_UID`，权限 `0660`，只允许本机普通用户 backend 连接；
- supervisor 只接受上表命令，参数只包含 experiment/topology/revision 和
  classes/policies；**不接受任意设备名或 shell 字符串**；
- `start` 最长等待 OSPFv3 收敛 60 s；失败时 `net.stop()` 后返回错误；
- 采集失败不中断 supervisor：写入 `collector_error` 事件，快照保留其他字段。

P1/P2 在没有 root/supervisor 时，backend 仍可提供 `/topology`（base JSON +
`data/lab_state.json`）和健康状态；遥测端点返回 `503`，
前端显示“supervisor 未运行”的降级提示。`netlab/scripts/mock_supervisor.py`
可在无 root 环境下产生合成快照，用于前端开发。

## 5. 遥测管线

### 5.1 数据源

| 指标 | 来源 | 频率 |
|---|---|---|
| 链路 rx/tx 字节 | `/sys/class/net/<if>/statistics/{rx,tx}_bytes` | 1 Hz |
| 链路错误/丢弃 | `/sys/class/net/<if>/statistics/{rx,tx}_{errors,dropped}` | 1 Hz |
| 每 class 字节/包/丢包/队列 | `tc -s class show dev <if>` | 1 Hz |
| qdisc 队列/丢包 | `tc -s qdisc show dev <if>` | 1 Hz |
| 每流吞吐/时延/抖动/丢包 | `iperf3 --json`、`ping`/`mtr` | 按实验 |
| SRv6 路径 | `ip -6 route get <dst>`、`tcpdump -v`（采样） | 按需 |

### 5.2 速率换算

```text
rx_mbps = (rx_bytes_now - rx_bytes_prev) * 8 / Δt_seconds / 1_000_000
```

- 首次采样只记录基线，不产生速率；
- `now < prev` 视为计数器重置，跳过该周期；
- 所有链路/class 指标保留 2 位小数；
- 1 分钟聚合写入 SQLite，原始 1 Hz 快照保留在内存环形缓冲（默认 5 分钟）。

实现：supervisor 的 `snapshot.events` 只包含 **自上一快照以来的新事件**
（避免每秒重复）；backend 把它们聚合到内存事件环，`/events` 与 WS 都从
这个环读取。实验生命周期由 backend 记录，supervisor 的同名事件被忽略；
CRUD 产生的 `policy_changed` 也由 backend 记录。

P2 路径指标：

- 每个 policy 用其 `src` ping 其 `dst` 的 IPv6 地址，结果按 `(src,dst)` 缓存 2 s；
- observed SID 来自 `encap_node` 上的 `ip -6 route get <dst>`；
- `observed != desired` → `degraded`，并产生 `sla_violation` 事件；
- inactive policy 的 status 为 `unknown`，不产生 down/sla 事件；
- 链路 rate 仍是所有 class 的合计；per-class 指标来自 `tc -s class`，
  P2 只对带 HTB 的 attachment 链路（h1-eth0）有 per-class 数据。

### 5.3 采集实现

- supervisor 内一个 `asyncio` 任务，每 1 s 遍历节点，调用受限命令；
- 每个 netns 用 `node.popen([...])`，不要 `shell=True`；
- 解析 `tc -s class` 时按 `classid` 映射到 `QoSClass`（P2 三个 class 都采集）；
- 采集失败不阻塞主循环，生成 `collector_error` 事件并降级；
- 前端只接收聚合快照，不直接调用 Mininet。

## 6. SRv6 + QoS 工作流

```text
1. 前端在 QoS/Paths 页面创建或修改 class/policy
2. backend 校验 → 写 data/lab_state.json（revision+1）
3. backend 调 supervisor apply（root）：
   - 校验 classes/policies（固定 attachment，不接受设备名）
   - 运行中：重建 HTB leaf + tc flower DSCP filter
   - 运行中：ip -6 route replace/del … encap seg6 segs … metric 1 dev <fixed if>
   - 未运行：只更新 supervisor 内存元数据
4. supervisor 回读 revision；失败则 backend 回滚持久化状态
5. start：supervisor 构建 IPNet（节点/链路/地址、seg6_enabled、
   OSPFv3、SRv6 End/End.X/End.DX6、演示流量、1 Hz 采集）
6. 打流 + 采集（iperf3、tc -s、接口计数、ping）
7. backend 聚合 → WS → 前端动画/图表
8. 人工 Activate policy → 原子切换 encap 路由 → policy_changed 事件；
   自动 SLA 触发重路由留到 P3
```

### 6.1 QoS 实现要点

- 链路出口用 HTB 做层级整形：每 class 一个 leaf class；
- P2 分类：iperf3 `--dscp` 写 Traffic Class，supervisor 用
  `tc flower ip_tos <dscp<<2>/0xfc flowid 5:XX`（`ip_tos` 同时匹配 IPv4 TOS
  与 IPv6 Traffic Class，ECN 位由 mask 0xfc 忽略）；
- 修改 class 时先删 filter + leaf qdisc/class，再重建三棵 leaf；
  `tc -s class` 计数器会重置，这是 P2 已知的取舍；
- rate/ceil/prio 修改立即生效；**修改 DSCP 后现有 iperf3 流仍用旧 DSCP**，
  需要 stop/start 实验让演示流重新打标（页面会显示配置，曲线可能落到
  root class，直到重启流量）；
- `tc -s class show` 是每 class 吞吐/丢包/backlog 的主要来源；
- 注意 IPMininet 文档的提醒：带宽整形和 netem 时延不要放在同一接口上，
  否则 HTB 计算会被 netem 队列干扰；需要时在中间加 switch 分离。

### 6.2 SRv6 实现要点

- `seg6_enabled` 要在所有转发接口上开启；
- IPMininet 提供 `enable_srv6`、`SRv6Encap`、`LocalSIDTable`、
  `SRv6EndFunction` / `End.X` / `End.T` / `End.DT6` / `End.B6` 等原语；
- IPMininet 没有完整 SRv6 policy/PCE：segment list 的选取由本项目简化实现
  （预定义候选路径 + 按 class 权重选择 + 阈值重路由）；
- **出接口选择**：IPMininet 的 `SRv6Encap` 固定用节点第一个接口；P2 的
  primary（第一 SID 属 r2）走 r1-eth0，backup（第一 SID 属 r3）必须走
  r1-eth1。supervisor 在 `start` 后用 `_reset_policy_routes()` 删除 IPMininet
  的首接口路由，再按“第一 SID 的 owner 与 encap 节点是否直连”选择 dev；
  不直连时回退到首接口，让 underlay 路由；
- 路径验证：`ip -6 route get`、`traceroute6`、`tcpdump -v` 看 SRH；
- 如果必须用 IS-IS：IPMininet 原生配置模块没有 isisd，需要借鉴 ROSE tutorial 的
  FRR 配置或自行扩展；否则先用 OSPFv3。

## 7. 前端设计

### 7.1 页面

| 页面 | 内容 |
|---|---|
| Overview | 实验状态、链路/路径健康、当前告警、关键 KPI、多 class 吞吐 |
| Topology | 主工作区：节点/链路/SID；overlay 切换 **health / cost / path**；链路表含 delay/cost/逐 class 指标 |
| Paths | policy 列表 + 创建/编辑/删除/激活；desired vs observed；SID 标签；逐段链路指标 |
| QoS | class 表 + 创建/编辑/删除；DSCP、rate/ceil、share；per-class 吞吐/backlog 曲线；演示流表 |
| Experiments | 创建/启动/停止、场景、历史、回放（P3） |
| Events | 时间线：拥塞、SLA、policy_changed、链路事件 |

P2 前端组件：

- `ClassForm.vue` / `PolicyForm.vue`：受控表单，前端先校验，后端错误显示在
  全局 alert；
- `PathInspector.vue`：policy 卡片 + Activate/Deactivate/Edit/Delete +
  desired/observed + per-segment 表；
- `TopologyCanvas.vue`：`overlay` prop 控制 health（利用率）/ cost（cost）/
  path（选中 policy 高亮）；
- `ClassChart.vue`：多 class 折线，`metric=tx_mbps|backlog_bytes|drops`；
- `LinkTable.vue`：cap/delay/cost/tx/rx/util + 逐 class chip（tx/drops/backlog）。

### 7.2 拓扑与流量动画

推荐先用 **ECharts** 完成 90% 的效果：

- `graph` 画节点/边；
- `lines` + `effect` 画流动粒子/拖尾；
- 边宽/颜色 = 利用率，粒子速度/密度 = 吞吐；
- 选中 policy 时用 `polyline: true` 沿 segment list 动画；
- class 颜色统一由后端 `QoSClass.color` 下发。

```js
series: [{
  type: 'lines',
  coordinateSystem: 'cartesian2d',
  polyline: true,
  effect: {
    show: true,
    period: 3,              // 越小越快；可按速率映射
    trailLength: 0.2,
    symbol: 'circle',
    symbolSize: 5
  },
  lineStyle: { width: 1, curveness: 0.1, opacity: 0.35 },
  data: links.map(l => ({
    coords: [[l.x1, l.y1], [l.x2, l.y2]],
    lineStyle: { width: 1 + 5 * l.utilization }
  }))
}]
```

需要“拓扑编辑/端口/路径拖拽”时，再引入 **AntV X6**；不要让 X6 和 ECharts
同时负责同一块画布。建议：X6 负责拓扑/路径编辑，ECharts 负责图表。

### 7.3 数据流与性能

- WebSocket 1 Hz；前端用 `requestAnimationFrame` 在两次快照之间插值；
- 只对 Top-N 活跃链路做粒子动画，其余用静态边宽/颜色；
- 历史图表按 1 s/5 s/1 min 降采样；
- 拓扑节点数控制在 12 以内（P1），避免布局和动画开销；
- 不在前端保存全量历史，只保留窗口数据。

### 7.4 QoS 可视化编码规范

> QoS 不是“把流量变快”，而是**拥塞时**按优先级分配队列、带宽和丢包。
> 空闲链路上 voice 和 bulk 都能跑满；只有制造拥塞，优先级才可见。

分三层展示，不要把三层混成一个指标：

| 层 | 内容 | 数据源 |
|---|---|---|
| 配置层（期望） | class 表：DSCP、priority、rate/ceil、queue；HTB 树 | `QoSClass` 模型 |
| 链路层（实测） | 总利用率、每 class 吞吐、backlog、drops | 接口计数 + `tc -s class` |
| 端到端（体验） | 每 policy 的 latency/jitter/loss、SLA、重路由 | DSCP 探针（ping/iperf3） |

视觉编码统一如下：

| 语义 | 推荐编码 | 不要用 |
|---|---|---|
| 链路总利用率 | 边颜色（绿→黄→红）+ 线宽；全站只选一种宽度语义 | 同时用宽度表示吞吐和利用率 |
| 每 class 吞吐 | 边上按 class 堆叠的色带；颜色由后端 `QoSClass.color` 下发 | 只用一种颜色表示所有 class |
| priority | class 泳道顺序、堆叠顺序、HTB 树层级 | **粒子速度** |
| 队列积压 | 出口节点旁的 buffer/backlog 条 | 只写一个数字 |
| drops / overlimits | 红色角标或闪烁；按 class 区分 | 混进总丢包 |
| latency / jitter / loss | 曲线 + Paths 卡片；如需动画，选中 policy 时单独开一个延迟视图 | 和吞吐共用同一条粒子的速度语义 |
| 路径 | 选中 policy 时沿 segment list 高亮/动画 | 所有路径同时动画 |

实现约束：

- **粒子速度最多表达一种语义**：默认编码吞吐，且只对 Top-N 活跃链路；如果要改
  表达时延，只对选中的 policy 单独开视图并更新图例，禁止在同一视图里混用。
  ECharts `lines.effect.period` 是 series 级，每链路不同速度需拆 series。
- **per-class 时延不能只靠 `tc`**：`tc -s class` 给 bytes/packets/drops/
  overlimits/backlog；latency/jitter/loss 需要按 DSCP 打标后用 ping/iperf3
  测量。页面上要区分“配置值”和“实测值”。
- QoS 是**出口**语义：拓扑上要标明方向/出口节点，避免把入方向也算进去。
- 演示叙事：正常 → bulk 打流造成拥塞 → voice 仍低时延、bulk backlog/丢包上升 →
  voice 越 SLA → 重路由 → 恢复。没有拥塞，QoS 页面只能看到配置，看不到效果。

## 8. 安全与部署

### 8.1 权限边界

- supervisor 以 root 运行，只接受 backend 的受限指令；
- backend 以普通用户运行；默认绑定 `127.0.0.1`；
- 所有命令走 allowlist：`tc`、`ip`、`iperf3`、`ping`、`traceroute6`、`tcpdump`（按需）；
- 禁止任意 shell、禁止把用户输入拼进命令；
- 大创阶段不做认证，但只在 VM/本机使用，不暴露到公网。

### 8.2 开发/生产

- 开发：Vite `:5173` + FastAPI `:8000`，Vite 代理 `/api`、`/ws`；
- 演示：`npm run build`，FastAPI 托管 `frontend/dist`，同源，无 CORS；
- 运行：VM + `tmux`/systemd；提供一键启动和清理脚本；
- 数据：SQLite 放 `data/`，实验输出放 `data/experiments/<id>/`。

## 9. 决策记录（ADR）

| ID | 决策 | 理由 | 代价 |
|---|---|---|---|
| ADR-001 | 前端用 Vue 3 + Vite + TS | 仪表盘型 SPA；ECharts/X6 框架无关；小团队上手快 | 若团队更熟 React，需重估 |
| ADR-002 | 前后端分离 | 实时 WS、独立开发、生产同源托管 | 多一个构建步骤 |
| ADR-003 | 仿真用 IPMininet v1.3.1 | SRv6/tc/FRR 原语成熟，省底座工作量 | Python 3.12/FRR 10.5+ 环境较重；无原生 IS-IS |
| ADR-004 | 聚合遥测，不常驻抓包 | 可扩展、开销低、贴合 QoS 语义 | 没有逐包细节，需按需抓包补充 |
| ADR-005 | Maeto 只做设计参考 | QoS/PCE/UI 形态高度相关 | 不能直接复用代码 |
| ADR-006 | MiniNAM 不进架构 | 桌面/Tkinter/逐包，无法 Web 化 | 少一个现成动画工具 |
| ADR-007 | 大创阶段不做认证 | 降低复杂度，本地演示 | 不能公网暴露 |
| ADR-008 | 实时遥测用 WebSocket，不用 SSE | 快照 + event 可复用一条连接；未来需要客户端→服务端控制；FastAPI 原生 WS | 重连/心跳/补齐要自己写 |
| ADR-009 | QoS 用“配置层 + 链路层 + 端到端”三层编码，不用粒子速度表达优先级 | 优先级是队列/丢包/时延语义，不是速度；用速度会误导演示 | 需要更多图表/面板 |
| ADR-010 | base JSON 作 seed，CRUD 只持久化 `data/lab_state.json` | 拓扑仍是单一事实来源；classes/policies 可版本化/回滚；supervisor 只接收两份列表 | 多一个状态文件；需 revision 同步 |
| ADR-011 | DSCP 分类用 iperf3 `--dscp` + `tc flower ip_tos` | 不依赖 ip6tables/nft；`ip_tos` 同时匹配 IPv4 TOS 与 IPv6 Traffic Class | 需在 VM 内验证 flower 对 SRv6 前的原始 IPv6 包生效 |
| ADR-012 | Activate 原子撤销同 `(encap_node,dst)` 的竞争 policy；P2 不做自动重路由 | 手动切换可演示、可解释；避免同一前缀两条 encap 路由 | 需用户先 Activate 备路径；自动 SLA 触发在 P3 |

## 10. 待验证问题

1. **已验证（2026-11-24）**：IPMininet v1.3.1 + Ubuntu 26.04 + Python 3.12 +
   apt FRR 10.5.1 可跑 OSPFv3 + SRv6 示例；前提是 daemon 在 `PATH`、
   root 在 `frr`/`frrvty` 组、`ospfd`/`ospf6d` 的 AppArmor 放行 `/tmp`
   （实验 VM 内 `aa-complain`）。详见 `docs/DEVELOPMENT.md#31-系统包与-frr`。
2. HTB + IPv6 分类：P1 已验证 `tc flower ip_proto udp dst_port` 可用，
   `tc -s class` 能读到每 class bytes/drops/overlimits。P2 改为 DSCP：
   `tc flower ip_tos <dscp<<2>/0xfc`（man `tc-flower` 明确说明 `ip_tos`
   匹配 IPv4 TOS 或 IPv6 traffic class）+ iperf3 `--dscp`。
   **待 VM 内最终验证**（需要重启 supervisor 加载 P2 代码）。
3. **已验证**：OSPFv3 足够支撑 SRv6 locator 可达性；P1 的 `fd00:2::/64`、
   `fd00:4::/64` locator 通过 OSPFv3 可达，不需要 IS-IS。P2 新增
   `fd00:3::/64`（r3 End.X）用于备路径，待 VM 内验证。
4. **已验证**：`ip -6 route get` 可看到 encap SID list；`ip -6 rule list` +
   `ip -6 route show table 1` 可看到 LocalSIDTable/End.X/End.DX6；
   `ping6` 可验证端到端。`traceroute6`/tcpdump 作为补充。
5. SQLite 是否足够；如果历史数据量大，再考虑 InfluxDB/Prometheus。
6. 前端选 ECharts-only 还是 ECharts + X6；P2 仍 ECharts-only（CRUD 用表单，
   不需要图编辑）。
7. **P2 暂停点**：CRUD/持久化/前端/单元测试与 mock e2e 已通过；真实 VM 需要
   先停止当前 P1 supervisor，再用新代码重启，才能验证 DSCP 分类、live apply、
   r3 备路径和激活切换。
