<script setup lang="ts">
import { graphic, type EChartsOption } from 'echarts'
import { computed } from 'vue'

import { useChart } from '../composables/useChart'
import type { HistoryPoint } from '../types'
import { clock, withAlpha } from '../utils/format'
import { theme } from '../utils/theme'

const props = defineProps<{
  history: HistoryPoint[]
  color: string
  rateMbps: number | null
  ceilMbps: number | null
  title?: string
}>()

const option = computed<EChartsOption>(() => {
  const points = props.history
  const values = points.map((point) => point.voice_mbps)
  const peak = Math.max(props.ceilMbps ?? 10, ...values, 1)
  const markLines: { yAxis: number; label?: { formatter: string } }[] = []
  if (props.rateMbps) {
    markLines.push({
      yAxis: props.rateMbps,
      label: { formatter: `rate ${props.rateMbps}` },
    })
  }

  return {
    backgroundColor: 'transparent',
    animationDurationUpdate: 650,
    grid: { left: 46, right: 16, top: 18, bottom: 26 },
    tooltip: {
      trigger: 'axis',
      backgroundColor: theme.surface,
      borderColor: theme.line,
      textStyle: { color: theme.ink, fontSize: 12 },
      valueFormatter: (value) => `${Number(value).toFixed(2)} Mbps`,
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
      axisLabel: { color: theme.faint, fontSize: 10 },
    },
    series: [
      {
        name: props.title ?? 'voice',
        type: 'line',
        smooth: true,
        showSymbol: false,
        lineStyle: { color: props.color, width: 2 },
        areaStyle: {
          color: new graphic.LinearGradient(0, 0, 0, 1, [
            { offset: 0, color: withAlpha(props.color, 0.35) },
            { offset: 1, color: withAlpha(props.color, 0.02) },
          ]),
        },
        markLine: markLines.length
          ? {
              silent: true,
              symbol: 'none',
              lineStyle: { color: theme.faint, type: 'dashed' },
              label: {
                color: theme.faint,
                fontSize: 10,
                position: 'insideStartTop',
              },
              data: markLines,
            }
          : undefined,
        data: points.map((point) => [point.ts, point.voice_mbps]),
      },
    ],
  }
})

const { el } = useChart(option)
</script>

<template>
  <section class="panel">
    <header class="panel__head">
      <h2>{{ title ?? 'Voice throughput' }}</h2>
      <span class="muted">last {{ history.length }}s · 1 Hz</span>
    </header>
    <div class="chart">
      <div ref="el" class="chart__canvas" />
      <div v-if="history.length === 0" class="chart__empty">
        等待遥测：启动实验后此处显示 voice class 的每类吞吐
      </div>
    </div>
  </section>
</template>
