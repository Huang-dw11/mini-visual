<script setup lang="ts">
import { graphic, type EChartsOption } from 'echarts'
import { computed } from 'vue'

import { useChart } from '../composables/useChart'
import type { HistoryPoint, QoSClass } from '../types'
import { clock, shortBytes, withAlpha } from '../utils/format'
import { theme } from '../utils/theme'

type Metric = 'tx_mbps' | 'backlog_bytes' | 'drops'

const props = withDefaults(
  defineProps<{
    history: HistoryPoint[]
    classes: QoSClass[]
    metric?: Metric
    title?: string
  }>(),
  { metric: 'tx_mbps' },
)

function valueOf(point: HistoryPoint, classId: string): number {
  const sample = point.classes[classId]
  if (!sample) return 0
  return sample[props.metric]
}

function formatValue(value: number): string {
  if (props.metric === 'tx_mbps') return `${value.toFixed(2)} Mbps`
  if (props.metric === 'backlog_bytes') return shortBytes(value)
  return `${Math.round(value)}`
}

const option = computed<EChartsOption>(() => {
  const points = props.history
  const series = props.classes.map((item, index) => ({
    name: item.name,
    type: 'line' as const,
    smooth: true,
    showSymbol: false,
    lineStyle: { color: item.color, width: 2 },
    areaStyle:
      index === 0
        ? {
            color: new graphic.LinearGradient(0, 0, 0, 1, [
              { offset: 0, color: withAlpha(item.color, 0.35) },
              { offset: 1, color: withAlpha(item.color, 0.02) },
            ]),
          }
        : undefined,
    data: points.map((point) => [point.ts, valueOf(point, item.id)]),
  }))

  const allValues = points.flatMap((point) =>
    props.classes.map((item) => valueOf(point, item.id)),
  )
  const peak = Math.max(1, ...allValues)

  return {
    backgroundColor: 'transparent',
    animationDurationUpdate: 650,
    color: props.classes.map((item) => item.color),
    grid: { left: 56, right: 16, top: 16, bottom: 26 },
    tooltip: {
      trigger: 'axis',
      backgroundColor: theme.surface,
      borderColor: theme.line,
      textStyle: { color: theme.ink, fontSize: 12 },
      valueFormatter: (value) => formatValue(Number(value)),
    },
    xAxis: {
      type: 'time',
      axisLine: { lineStyle: { color: theme.line } },
      axisLabel: {
        color: theme.faint,
        fontSize: 10,
        hideOverlap: true,
        formatter: (value: number | string) => clock(Number(value)),
      },
      axisTick: { show: false },
    },
    yAxis: {
      type: 'value',
      max: Math.ceil(peak * 1.15),
      splitLine: { lineStyle: { color: theme.grid } },
      axisLabel: {
        color: theme.faint,
        fontSize: 10,
        formatter: (value: number) => formatValue(value),
      },
    },
    series,
  }
})

const { el } = useChart(option)

const heading = computed(() => props.title ?? 'Class throughput')
const unit = computed(() => {
  if (props.metric === 'tx_mbps') return 'Mbps'
  if (props.metric === 'backlog_bytes') return 'bytes'
  return 'packets'
})
</script>

<template>
  <section class="panel">
    <header class="panel__head">
      <h2>{{ heading }}</h2>
      <span class="muted">
        {{ unit }} · last {{ history.length }}s · 1 Hz
      </span>
    </header>
    <div class="chart">
      <div ref="el" class="chart__canvas" />
      <div v-if="history.length === 0" class="chart__empty">
        等待遥测：启动实验后此处显示每个 QoS class 的时序
      </div>
    </div>
  </section>
</template>
