<script setup lang="ts">
import { computed } from 'vue'

import type {
  ClassStats,
  QoSClass,
  TelemetrySnapshot,
  TopologyInfo,
} from '../types'
import { mbps, pct, utilizationColor } from '../utils/format'

function rate(value: number): string {
  if (value >= 100) return value.toFixed(0)
  if (value >= 10) return value.toFixed(1)
  return value.toFixed(2)
}

const props = defineProps<{
  topology: TopologyInfo | null
  snapshot: TelemetrySnapshot | null
}>()

const classMap = computed<Map<string, QoSClass>>(
  () => new Map((props.topology?.qos_classes ?? []).map((item) => [item.id, item])),
)

const rows = computed(() =>
  (props.topology?.links ?? []).map((link) => {
    const stats = props.snapshot?.links.find(
      (item) => item.link_id === link.id,
    )
    const classStats: ClassStats[] = (props.snapshot?.classes ?? []).filter(
      (item) => item.link_id === link.id,
    )
    return {
      link,
      tx: stats?.tx_mbps ?? 0,
      rx: stats?.rx_mbps ?? 0,
      utilization: stats?.utilization ?? 0,
      errors: stats?.errors ?? 0,
      color: utilizationColor(stats?.utilization ?? 0),
      classStats,
    }
  }),
)

function classColor(classId: string): string {
  return classMap.value.get(classId)?.color ?? '#70757c'
}
</script>

<template>
  <section class="panel">
    <header class="panel__head">
      <h2>Links</h2>
      <span class="muted">{{ rows.length }} links · Mbps · egress shaping on h1-eth0</span>
    </header>
    <div class="table-wrap">
      <table class="data-table data-table--compact">
        <thead>
          <tr>
            <th>Link</th>
            <th>Cap</th>
            <th>Delay</th>
            <th>Cost</th>
            <th>tx</th>
            <th>rx</th>
            <th>Util</th>
            <th>Classes</th>
            <th>Err</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in rows" :key="row.link.id">
            <td class="mono">{{ row.link.src }}→{{ row.link.dst }}</td>
            <td class="mono">{{ rate(row.link.capacity_mbps) }}</td>
            <td class="mono">{{ row.link.delay_ms }} ms</td>
            <td class="mono">{{ row.link.cost }}</td>
            <td class="mono">{{ rate(row.tx) }}</td>
            <td class="mono">{{ rate(row.rx) }}</td>
            <td>
              <div class="util">
                <div class="util__bar">
                  <span
                    :style="{
                      width: `${Math.min(row.utilization * 100, 100)}%`,
                      background: row.color,
                    }"
                  />
                </div>
                <span class="mono">{{ pct(row.utilization) }}</span>
              </div>
            </td>
            <td>
              <div v-if="row.classStats.length" class="class-chips">
                <span
                  v-for="stat in row.classStats"
                  :key="stat.class_id"
                  class="class-chip"
                  :style="{ borderColor: classColor(stat.class_id) }"
                  :title="`${stat.class_id}: ${mbps(stat.tx_mbps)} · drops ${stat.drops} · backlog ${stat.backlog_bytes} B`"
                >
                  <i class="dot" :style="{ background: classColor(stat.class_id) }" />
                  {{ stat.class_id }} {{ mbps(stat.tx_mbps) }}
                  <em v-if="stat.drops" class="text-bad">↓{{ stat.drops }}</em>
                </span>
              </div>
              <span v-else class="muted">–</span>
            </td>
            <td :class="{ 'text-bad': row.errors > 0 }">{{ row.errors }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>
