# 参考项目与许可证

本项目**不 vendor** 上游项目。运行时依赖通过包管理固定版本；仅把需要的参考项目
浅克隆到 `references/` 作为只读资料。`references/` 已被 `.gitignore` 忽略。

```bash
./scripts/fetch-references.sh
```

脚本优先 `git clone --depth 1`；如果 GitHub git 连接被重置，会自动回退到
codeload tarball。当前本地快照为 2026-11-22：Mininet（mimi-net）`master`、
IPMininet `v1.3.1`、ROSE tutorial `master`、Maeto `main`。
tarball 快照不带 `.git`。

手动 ZIP 导入：

```bash
./scripts/import-reference.sh mininet ~/Downloads/mininet-master.zip
./scripts/import-reference.sh ipmininet ~/Downloads/ipmininet-1.3.1.zip
./scripts/import-reference.sh rose-srv6-tutorial ~/Downloads/rose-srv6-tutorial-master.zip
./scripts/import-reference.sh maeto ~/Downloads/Maeto-main.zip
```

## 1. 需要拉到本地的项目

| 本地目录 | 上游 | 许可证 | 拉取？ | 用途 |
|---|---|---|---|---|
| `references/mininet/` | [mimi-net/mininet](https://github.com/mimi-net/mininet) | BSD-3-Clause | ✅ | IPMininet v1.3.1 固定的 Mininet fork；**装进 backend venv** 的本地源码 |
| `references/ipmininet/` | [mimi-net/ipmininet](https://github.com/mimi-net/ipmininet) | GPL-2.0 | ✅ | 读 `srv6.py`、`link.py`、`docs/tc.rst`、`examples/`；实际运行用 v1.3.1 依赖 |
| `references/rose-srv6-tutorial/` | [netgroup/rose-srv6-tutorial](https://github.com/netgroup/rose-srv6-tutorial) | Apache-2.0 | ✅ | FRR IS-IS/SRv6/nodeconf、Node Manager 集成方式 |
| `references/maeto/` | [saphalpdyl/Maeto](https://github.com/saphalpdyl/Maeto) | Apache-2.0 | ✅ | QoS/SLA/PCE/拓扑路径 UI 设计参考；Go/Elixir/Containerlab，不是 Mininet |
| `references/sflow-mininet-dashboard/` | [sflow-rt/mininet-dashboard](https://github.com/sflow-rt/mininet-dashboard) | MIT（应用代码） | 可选 | 实时 flow/weathermap 参考；依赖 OVS sFlow，不是 SRv6 主方案 |

> **本机已有系统 Mininet**：`/home/hdw/mininet`（2.3.1b4，commit `119e717`），
> `mn` 在 `/usr/local/bin/mn`。不要迁移进项目；它和 `references/mininet/`
> 是二选一的 Python 包来源。

> **不需要克隆**：ECharts、AntV X6、Vue、React Flow 等前端库用 npm 安装；
> SDN_Topology_Visualizer、MiniNAM fork 只作阅读/演示，不进入项目；
> ROSE control-plane 只在后期需要 Node Manager/SRv6-PM 时再看。

## 2. 各项目怎么用

### 2.1 IPMininet（GPL-2.0）

- **运行时**：优先用 `references/ipmininet/` 本地源码
  （`uv pip install --no-deps ../references/ipmininet`），Python 3.12、FRR 10.5+/10.7。
  Mininet 从 `references/mininet/` 或 `/home/hdw/mininet` 装进 venv。
  也可用 `git+https://github.com/mimi-net/ipmininet.git@v1.3.1`（网络允许时）。
- **看什么**：
  - `ipmininet/srv6.py`：`enable_srv6`、`LocalSIDTable`、`SRv6Encap`、End/End.X/End.T/End.DT6/End.B6。
  - `ipmininet/link.py` + `docs/tc.rst`：`bw`、`delay`、`jitter`、`loss`、HTB/HFSC/TBF/RED/ECN。
  - `ipmininet/examples/srv6.py`、`tc_network.py`、`tc_advanced_network.py`。
- **注意**：
  - 原 `cnp3/ipmininet` 停在 v1.1（2022）；用 `mimi-net` 的 v1.3.x。
  - 原生配置模块没有 **IS-IS**（只有 OSPFv3/BGP/RIPng/OpenR/PIM 等）。
    若必须 IS-IS，参考 ROSE tutorial 的 FRR 配置，或自行扩展。
  - GPL-2.0：以依赖方式使用；不要把源码复制进本项目。

### 2.2 ROSE SRv6 Tutorial（Apache-2.0）

- **看什么**：
  - `nets/8r-1c-in-band-isis/isis8d.py`：Mininet 拓扑 + FRR + IS-IS + controller 的启动方式。
  - `nodeconf/r*/start.sh`、`zebra.conf`、`isisd.conf`：FRR 配置与 `seg6_enabled` 设置。
  - `.env` 里的 `NODE_MANAGER_PATH` / `START_NODE_MANAGERS`：Node Manager 集成点。
- **注意**：它是 shell/nodeconf 风格，不是 IPMininet API；优先把有用的 FRR 配置
  转成 `netlab/configs/` 模板，而不是照搬整棵目录。

### 2.3 Maeto（Apache-2.0）

- **定位**：SRv6 SD-WAN 平台（Go control-plane/agent + Elixir Phoenix LiveView pane +
  C FRR 模块 + Containerlab），**不是 Mininet**。
- **看什么**：
  - `README.md`：classes/tiers/tenants、DSCP、带宽预留、PCE 加权代价、hysteresis/hold-down。
  - `services/maeto-pane/Maeto.design.md`：拓扑为主工作区、因果链、第一类对象、导航。
  - `services/maeto-pane/assets/js/topology.js`：AntV X6 自定义节点/边/overlay/布局。
  - `docs/images/screenshots/`：Links、Segments、Drilldown、Simulator。
- **借什么**：
  - QoS class/tier/SLA 的数据语义；
  - “telemetry → cost → path → SID list → dataplane → observed”的因果链 UI；
  - desired path / segment list / SID 标签 / 路径 overlay；
  - link 表的 reserved%、delay、IGP/TE metric 展示。
- **不要**：移植 Go/Elixir/Containerlab；它的 live demo 只用来找灵感。
- **注意**：GitHub 是只读镜像，主开发在 Forgejo/GitLab；作者说明是 hobby project，
  前端有 AI 辅助，不能当成熟工程范本。

### 2.4 sFlow-RT Mininet Dashboard（可选，MIT 应用代码）

- **用途**：实时 Mininet flow/weathermap 的参考；MIT 应用代码。
- **限制**：依赖 OVS 的 sFlow 数据面，而我们的 SRv6 是 Linux 路由器；
  要在每个 netns 跑 hsflowd，或改用 OVS underlay，复杂度高。
  sFlow-RT 本体是 InMon 的免费产品，核心不是 OSI 开源，使用前确认许可。
- **结论**：只作为“别人怎么做实时 flow 面板”的参考，不作为主方案。

## 3. 不拉取、只阅读的项目

| 项目 | 许可证 | 用途 | 结论 |
|---|---|---|---|
| [SDN_Topology_Visualizer](https://github.com/Khaledak74/SDN_Topology_Visualizer) | MIT | POX + OVS + React 安全面板 | UI 功能参考；Python 2.7/OpenFlow，不能做 SRv6 基座 |
| [MiniNAM fork](https://github.com/BelogaevIDLab/MiniNAM_fork) | GPL-2.0 | Tkinter 逐包动画 | 只做本地演示/调试，不进架构 |
| [ROSE Control Plane](https://github.com/netgroup/rose-srv6-control-plane) | Apache-2.0 | Controller + Node Manager + 拓扑 DB | 后期需要 Node Manager/SRv6-PM 时再看；不整仓引入 |

## 4. 许可证注意事项

- **GPL-2.0**（IPMininet、MiniNAM）：以独立进程/依赖方式使用通常没问题；
  复制源码到本项目会带来 GPL 义务。复制前先确认项目最终许可证。
- **Apache-2.0**（ROSE、Maeto）：可复用，但需保留版权/许可声明，并标注修改。
- **MIT**（X6、Cytoscape.js、React Flow、sFlow 应用）：宽松，保留声明即可。
- 本项目许可证尚待确定；在确定前默认“内部教学/科研使用”，不要对外分发参考代码副本。

## 5. 本地参考项目目录约定

- `references/<name>/` 是独立快照/克隆（tarball 快照可能没有 `.git`），不加入本项目构建；
- 不在 `references/` 内执行 `make`、`docker`、`setup.py`；
- 需要引用某段代码时，复制到 `netlab/configs/` 或 `backend/app/...`，
  并在文件头注明来源、版本/commit、许可证；
- 参考项目更新时重新 clone，不要在本项目里改它们。
