<script setup lang="ts">
import type { EChartsOption } from 'echarts'
import { computed } from 'vue'

import { useChart } from '../composables/useChart'
import type { LinkStats, SRv6Policy, TelemetrySnapshot, TopologyInfo } from '../types'
import {
  classColor,
  mbps,
  pct,
  utilizationColor,
} from '../utils/format'
import { linkIdForPair, policyNodePath } from '../utils/layout'
import { theme } from '../utils/theme'

const props = defineProps<{
  topology: TopologyInfo | null
  snapshot: TelemetrySnapshot | null
  selectedPolicyId: string | null
}>()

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

const option = computed<EChartsOption>(() => {
  const topo = props.topology
  if (!topo) return { series: [] }

  const stats = new Map<string, LinkStats>(
    (props.snapshot?.links ?? []).map((item) => [item.link_id, item]),
  )
  const onPath = new Set(pathNodes.value)
  const highlighted = pathLinks.value
  const hasPath = policy.value !== null

  const nodes = topo.nodes.map((node) => {
    const active = hasPath && onPath.has(node.id)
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
    const active = hasPath && highlighted.has(link.id)
    return {
      source: link.src,
      target: link.dst,
      value: stat?.tx_mbps ?? 0,
      lineStyle: {
        color: active ? accent.value : utilizationColor(utilization),
        width: active ? 4 : 1 + utilization * 6,
        opacity: active ? 0.95 : 0.7,
        curveness: 0.04,
      },
      label: {
        show: utilization > 0.05,
        formatter: stat
          ? `${mbps(stat.tx_mbps)} · ${pct(utilization)}`
          : '',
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
      return (
        `<b>${link.id}</b><br/>${link.src} → ${link.dst}<br/>` +
        `capacity: ${mbps(link.capacity_mbps)}<br/>` +
        `tx: ${mbps(stat?.tx_mbps ?? 0)} · rx: ${mbps(stat?.rx_mbps ?? 0)}<br/>` +
        `utilization: ${pct(stat?.utilization ?? 0)}`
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
      <span class="legend__item">
        <i class="legend__swatch" :style="{ background: theme.ok }" />&lt; 50%
      </span>
      <span class="legend__item">
        <i class="legend__swatch" :style="{ background: theme.warn }" />50–80%
      </span>
      <span class="legend__item">
        <i class="legend__swatch" :style="{ background: theme.bad }" />≥ 80%
      </span>
      <span v-if="policy" class="legend__item legend__item--path">
        <i class="legend__swatch" :style="{ background: accent }" />
        {{ policy.name }}
      </span>
      <span class="legend__hint">滚轮缩放 · 拖拽平移 · 点击节点/链路看详情</span>
    </div>
  </div>
</template>
