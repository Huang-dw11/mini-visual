# Frontend — Claude Code 规则

## 先读

- `../docs/ARCHITECTURE.md`（数据模型、WS 报文、页面/动画设计）
- `../docs/DEVELOPMENT.md#1-前端选型与前后端分离`
- `README.md`（本目录）

## 技术栈（已定）

Vue 3 + Vite + TypeScript（strict）+ Vue Router + Pinia + ECharts。
拓扑/路径编辑需要时再加 AntV X6（`@antv/x6-vue-shape`）。

## 组件边界

```text
src/api/         REST/WS 客户端，不写业务规则
src/components/  TopologyCanvas、LinkTable、ClassChart、PathInspector、EventTimeline
src/views/       Overview、Topology、Paths、QoS、Experiments、Events
src/stores/      experiment、telemetry、selection
src/types/       与后端 Pydantic 模型同构
src/utils/       插值、颜色、降采样、格式化
```

- 页面只做编排；图表/拓扑封装成组件。
- ECharts 只封装一次（`useChart`/`EChart`），卸载时 `dispose()`。
- 不要为每条边/每个图表建独立 `setInterval`；统一由 store 的 1 Hz 快照驱动。
- 不要在前端保存全量历史；只保留显示窗口。

## 可视化规则

- **流量动画用 ECharts**：`lines` + `effect`（`trailLength`、`symbolSize`），
  多段 SRv6 路径用 `polyline: true`。
- **X6 只用于编辑页**：端口、锚点、连线路由、snapline、history、stencil。
  不要让 X6 和 ECharts 共用同一块画布。
- 链路：边宽/颜色 = 利用率；粒子速度/密度 = 吞吐；方向 = 流量方向。
- 路径：选中 policy 时高亮 segment list，显示 SID 标签和逐段指标；
  desired vs observed 要能区分。
- class 颜色由后端 `QoSClass.color` 下发，前端不要另造一套。
- 只对 Top-N 活跃链路做粒子动画；其余用静态样式。
- 1 Hz 数据在客户端插值到 60fps；页面隐藏时暂停动画。

## 数据/接口

- REST 前缀 `/api/v1`；WS `/ws/telemetry?experiment_id=...`。
- 类型放 `src/types/`，字段与 `docs/ARCHITECTURE.md` 一致；
  后端改字段时同步更新。
- 不要发明后端不存在的端点；先查 `../docs/ARCHITECTURE.md` 的 API 表。
- 错误/空数据/断线要有 UI 状态；WS 断线重连后拉 `/telemetry/snapshot` 补齐。
- 大创阶段不做登录；不要加认证/权限页面。

## 开发命令

```bash
cd frontend
npm install
npm run dev
npm run type-check
npm run build
```

## 开发约定

- 先读文档和现有组件，再写代码；不要整页重写。
- 保持 TypeScript strict；不要用 `any` 绕过类型。
- 新组件放对目录，命名与现有风格一致。
- 可视化改动要附一张截图/录屏或说明如何本地验证。
- 参考 Maeto 的 UI 设计（`../references/maeto/services/maeto-pane/Maeto.design.md`、
  `assets/js/topology.js`、截图），但不要复制它的 Elixir/LiveView 代码。
- 不要引入第二套图表库/图编辑库；ECharts + 可选 X6 足够。
