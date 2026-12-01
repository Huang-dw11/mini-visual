<script setup lang="ts">
import type { EChartsOption } from 'echarts'
import { computed } from 'vue'

import { useChart } from '../composables/useChart'
import type {
  ClassStats,
  LinkStats,
  OverlayMode,
  SRv6Policy,
  TelemetrySnapshot,
  TopologyInfo,
} from '../types'
import { classColor, mbps, pct, utilizationColor } from '../utils/format'
import { linkIdForPair, policyNodePath } from '../utils/layout'
import { theme } from '../utils/theme'

const props = withDefaults(
  defineProps<{
    topology: TopologyInfo | null
    snapshot: TelemetrySnapshot | null
    selectedPolicyId: string | null
    overlay?: OverlayMode
  }>(),
  { overlay: 'path' },
)

interface TooltipLike {
  dataType?: string
  data?: { id?: string; source?: string; target?: string }
}

const policy = computed<SRv6Policy | null>(
  () =>
    props.topology?.srv6_policies.find(
      (item) => item.id === props.selectedPolicyId,
    ) ?? null,
)

const pathNodes = computed(() =>
  policyNodePath(props.topology, policy.value),
)

const pathLinks = computed(() => {
  const ids = new Set<string>()
  const nodes = pathNodes.value
  for (let i = 0; i < nodes.length - 1; i += 1) {
    const linkId = linkIdForPair(props.topology, nodes[i], nodes[i + 1])
    if (linkId) ids.add(linkId)
  }
  return ids
})

const accent = computed(() =>
  classColor(props.topology, policy.value?.class_id),
)

const costRange = computed(() => {
  const costs = (props.topology?.links ?? []).map((item) => item.cost)
  if (costs.length === 0) return { min: 0, max: 1 }
  return { min: Math.min(...costs), max: Math.max(...costs) }
})

function costRatio(cost: number): number {
  const { min, max } = costRange.value
  if (max <= min) return 0
  return (cost - min) / (max - min)
}

const option = computed<EChartsOption>(() => {
  const topo = props.topology
  if (!topo) return { series: [] }

  const stats = new Map<string, LinkStats>(
    (props.snapshot?.links ?? []).map((item) => [item.link_id, item]),
  )
  const classStats = new Map<string, ClassStats[]>()
  for (const item of props.snapshot?.classes ?? []) {
    const list = classStats.get(item.link_id) ?? []
    list.push(item)
    classStats.set(item.link_id, list)
  }

  const onPath = new Set(pathNodes.value)
  const highlighted = pathLinks.value
  const hasPath = policy.value !== null
  const mode = props.overlay

  const nodes = topo.nodes.map((node) => {
    const active = mode === 'path' && hasPath && onPath.has(node.id)
    return {
      id: node.id,
      name: node.id,
      x: node.x ?? 0,
      y: node.y ?? 0,
      symbol: 'circle',
      symbolSize: node.kind === 'router' ? 46 : 30,
      itemStyle: {
        color: node.kind === 'router' ? theme.surface : theme.sunken,
        borderColor: active ? accent.value : theme.lineStrong,
        borderWidth: active ? 2.5 : 1.5,
        shadowBlur: active ? 12 : 0,
        shadowColor: active ? accent.value : 'transparent',
      },
      label: {
        show: true,
        position: 'bottom' as const,
        distance: 8,
        color: active ? theme.ink : theme.muted,
        fontSize: 12,
        fontWeight: node.kind === 'router' ? 600 : 500,
      },
    }
  })

  const links = topo.links.map((link) => {
    const stat = stats.get(link.id)
    const utilization = stat?.utilization ?? 0
    const onSelectedPath = hasPath && highlighted.has(link.id)

    let color = utilizationColor(utilization)
    let width = 1 + utilization * 6
    let opacity = 0.7
    let labelText = stat ? `${mbps(stat.tx_mbps)} · ${pct(utilization)}` : ''

    if (mode === 'cost') {
      const ratio = costRatio(link.cost)
      color = utilizationColor(ratio)
      width = 1 + ratio * 5
      opacity = 0.85
      labelText = `cost ${link.cost}`
    } else if (mode === 'path') {
      if (onSelectedPath) {
        color = accent.value
        width = 4 + utilization * 2
        opacity = 0.95
      } else {
        opacity = 0.35
        width = 0.8 + utilization * 2
      }
    }

    return {
      source: link.src,
      target: link.dst,
      value: stat?.tx_mbps ?? 0,
      lineStyle: { color, width, opacity, curveness: 0.04 },
      label: {
        show: utilization > 0.05 || mode === 'cost',
        formatter: labelText,
        color: theme.muted,
        fontSize: 10,
        backgroundColor: `${theme.canvas}cc`,
        padding: [2, 4] as [number, number],
        borderRadius: 3,
      },
    }
  })

  const formatTooltip = (raw: unknown): string => {
    const params = raw as TooltipLike
    if (params.dataType === 'node') {
      const id = params.data?.id ?? ''
      const node = topo.nodes.find((item) => item.id === id)
      if (!node) return id
      const sids = node.sids.length ? node.sids.join('<br/>') : '–'
      return `<b>${node.id}</b> · ${node.kind}<br/>role: ${node.role ?? '–'}<br/>SID: ${sids}`
    }
    if (params.dataType === 'edge') {
      const src = params.data?.source ?? ''
      const dst = params.data?.target ?? ''
      const link = topo.links.find(
        (item) => item.src === src && item.dst === dst,
      )
      if (!link) return `${src} → ${dst}`
      const stat = stats.get(link.id)
      const perClass = (classStats.get(link.id) ?? [])
        .map(
          (item) =>
            `<span style="color:${classColor(topo, item.class_id)}">●</span> ` +
            `${item.class_id}: ${mbps(item.tx_mbps)} · drops ${item.drops}`,
        )
        .join('<br/>')
      return (
        `<b>${link.id}</b><br/>${link.src} → ${link.dst}<br/>` +
        `capacity: ${mbps(link.capacity_mbps)} · delay ${link.delay_ms} ms · cost ${link.cost}<br/>` +
        `tx: ${mbps(stat?.tx_mbps ?? 0)} · rx: ${mbps(stat?.rx_mbps ?? 0)}<br/>` +
        `utilization: ${pct(stat?.utilization ?? 0)}` +
        (perClass ? `<br/>${perClass}` : '')
      )
    }
    return ''
  }

  return {
    backgroundColor: 'transparent',
    animationDurationUpdate: 700,
    animationEasingUpdate: 'cubicOut',
    tooltip: {
      trigger: 'item',
      backgroundColor: theme.surface,
      borderColor: theme.line,
      textStyle: { color: theme.ink, fontSize: 12 },
      formatter: formatTooltip,
    },
    series: [
      {
        type: 'graph',
        layout: 'none',
        roam: true,
        draggable: true,
        data: nodes,
        links,
        edgeSymbol: ['none', 'none'],
        emphasis: { focus: 'adjacency' },
      },
    ],
  }
})

const { el } = useChart(option)
</script>

<template>
  <div class="topology">
    <div ref="el" class="topology__canvas" />
    <div class="topology__legend">
      <template v-if="overlay === 'cost'">
        <span class="legend__item">
          <i class="legend__swatch" :style="{ background: theme.ok }" />
          cost {{ costRange.min }}
        </span>
        <span class="legend__item">
          <i class="legend__swatch" :style="{ background: theme.warn }" />
          cost {{ Math.round((costRange.min + costRange.max) / 2) }}
        </span>
        <span class="legend__item">
          <i class="legend__swatch" :style="{ background: theme.bad }" />
          cost {{ costRange.max }}
        </span>
      </template>
      <template v-else>
        <span class="legend__item">
          <i class="legend__swatch" :style="{ background: theme.ok }" />&lt; 50%
        </span>
        <span class="legend__item">
          <i class="legend__swatch" :style="{ background: theme.warn }" />50–80%
        </span>
        <span class="legend__item">
          <i class="legend__swatch" :style="{ background: theme.bad }" />≥ 80%
        </span>
      </template>
      <span v-if="overlay === 'path' && policy" class="legend__item legend__item--path">
        <i class="legend__swatch" :style="{ background: accent }" />
        {{ policy.name }}
      </span>
      <span class="legend__hint">滚轮缩放 · 拖拽平移 · 点击节点/链路看详情</span>
    </div>
  </div>
</template>
