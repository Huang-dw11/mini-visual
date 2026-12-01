# Frontend

Vue 3 + Vite + TypeScript 单页应用：拓扑、SRv6 路径、QoS 曲线、事件时间线。

## 技术栈

- Vue 3 + Vite + TypeScript（`strict`）
- Vue Router、Pinia
- ECharts：拓扑、流动线、时序图
- 不引入 UI 框架：P2 的 class/policy 编辑器用原生表单 + CSS tokens
- AntV X6：仅当需要拓扑/路径拖拽编辑时引入

> React 替代方案：React + Vite + TS + React Flow + ECharts。架构不变；
> 团队更熟 React 时再切换，见 [`../docs/DEVELOPMENT.md`](../docs/DEVELOPMENT.md)。

## React Flow vs AntV X6

- **流量动画用 ECharts**：`lines` + `effect` 做流动粒子/拖尾，`polyline: true`
  沿 SRv6 segment list 动画；这是本项目的主视图。
- **X6 只用于拓扑/路径编辑**：端口、锚点、连线路由、snapline、history、stencil
  等编辑能力比 ECharts 完整；Vue 用 `@antv/x6-vue-shape` 渲染自定义节点。
- **不要让 X6 和 ECharts 共用同一块画布**：编辑页用 X6，运行/监控页用 ECharts。
- P1 拓扑只读；P2 的 class/policy 编辑用普通表单（`ClassForm`/`PolicyForm`），
  不需要 X6；只有以后要拖拽拓扑/端口时才引入 X6。

## 目录

```text
src/
├── api/          REST / WebSocket 客户端（含 CRUD）
├── components/   TopologyCanvas、LinkTable、ClassChart、PathInspector、
│                 ClassForm、PolicyForm、EventList
├── views/        Overview、Topology、Paths、QoS、Events
├── stores/       Pinia：telemetry（拓扑/快照/历史/CRUD 动作）
├── types/        与后端模型同构的 TS 类型
└── utils/        颜色、格式化、路径布局
```

## 页面（P2）

- **Overview**：实验状态、健康摘要、当前告警、多 class 吞吐；
- **Topology**：主工作区；节点/链路/SID；overlay **health / cost / path**；
  链路表含 delay/cost/逐 class chip；
- **Paths**：policy 创建/编辑/删除/激活；desired vs observed；SID 标签；
  逐段链路指标；
- **QoS**：class 创建/编辑/删除；DSCP、rate/ceil、share；per-class
  吞吐/backlog 曲线；演示流表；
- **Events**：时间线（含 `policy_changed`）。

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
