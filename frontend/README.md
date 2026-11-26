# Frontend

Vue 3 + Vite + TypeScript 单页应用：拓扑、SRv6 路径、QoS 曲线、事件时间线。

## 技术栈

- Vue 3 + Vite + TypeScript（`strict`）
- Vue Router、Pinia
- ECharts：拓扑、流动线、时序图
- Naive UI 或 Element Plus（二选一，P1 再定）
- AntV X6：仅当需要拓扑/路径编辑时引入

> React 替代方案：React + Vite + TS + React Flow + ECharts。架构不变；
> 团队更熟 React 时再切换，见 [`../docs/DEVELOPMENT.md`](../docs/DEVELOPMENT.md)。

## React Flow vs AntV X6

- **流量动画用 ECharts**：`lines` + `effect` 做流动粒子/拖尾，`polyline: true`
  沿 SRv6 segment list 动画；这是本项目的主视图。
- **X6 只用于拓扑/路径编辑**：端口、锚点、连线路由、snapline、history、stencil
  等编辑能力比 ECharts 完整；Vue 用 `@antv/x6-vue-shape` 渲染自定义节点。
- **不要让 X6 和 ECharts 共用同一块画布**：编辑页用 X6，运行/监控页用 ECharts。
- P1 可以完全不做编辑：拓扑从 JSON 渲染，只读；P2 再加 X6 编辑器。

## 目录

```text
src/
├── api/          REST / WebSocket 客户端
├── components/   TopologyCanvas、LinkTable、ClassChart、PathInspector
├── views/        Overview、Topology、Paths、QoS、Experiments、Events
├── stores/       Pinia：experiment、telemetry、selection
├── types/        与后端模型同构的 TS 类型
└── utils/        插值、颜色、降采样、格式化
```

## 页面

- **Overview**：实验状态、健康摘要、当前告警；
- **Topology**：主工作区；节点/链路/SID、流量动画、overlay 切换；
- **Paths**：policy 列表、desired vs observed、SID 列表、逐段指标；
- **QoS**：class、DSCP、队列参数、每 class 吞吐/丢包/队列；
- **Experiments**：创建/启动/停止、场景、历史/回放；
- **Events**：时间线。

## 开发

```bash
cd frontend
npm install
npm run dev          # http://127.0.0.1:5173
npm run type-check
npm run build
```

Vite 代理 `/api` 与 `/ws` 到 `http://127.0.0.1:8000`，见
[`../docs/DEVELOPMENT.md`](../docs/DEVELOPMENT.md#13-前后端分离要)。

## 可视化约定

- 链路：边宽/颜色 = 利用率；流动粒子 = 吞吐；class 颜色由后端下发；
- 路径：选中 policy 时用 `lines` + `polyline` 沿 segment list 动画；
- 时间序列：ECharts 折线/面积图，1 s/5 s/1 min 降采样；
- 性能：1 Hz 数据客户端插值；只动画 Top-N 活跃链路；组件卸载 `dispose()`；
- 不在前端保存全量历史；不常驻逐包数据。

数据模型与 WS 报文见 [`../docs/ARCHITECTURE.md`](../docs/ARCHITECTURE.md)。
