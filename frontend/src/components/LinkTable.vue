<script setup lang="ts">
import { computed } from 'vue'

import type { TelemetrySnapshot, TopologyInfo } from '../types'
import { pct, utilizationColor } from '../utils/format'

function rate(value: number): string {
  if (value >= 100) return value.toFixed(0)
  if (value >= 10) return value.toFixed(1)
  return value.toFixed(2)
}

const props = defineProps<{
  topology: TopologyInfo | null
  snapshot: TelemetrySnapshot | null
}>()

const rows = computed(() =>
  (props.topology?.links ?? []).map((link) => {
    const stats = props.snapshot?.links.find(
      (item) => item.link_id === link.id,
    )
    return {
      link,
      tx: stats?.tx_mbps ?? 0,
      rx: stats?.rx_mbps ?? 0,
      utilization: stats?.utilization ?? 0,
      errors: stats?.errors ?? 0,
      color: utilizationColor(stats?.utilization ?? 0),
    }
  }),
)
</script>

<template>
  <section class="panel">
    <header class="panel__head">
      <h2>Links</h2>
      <span class="muted">{{ rows.length }} links · Mbps</span>
    </header>
    <div class="table-wrap">
      <table class="data-table data-table--compact">
        <thead>
          <tr>
            <th>Link</th>
            <th>Cap</th>
            <th>tx</th>
            <th>rx</th>
            <th>Util</th>
            <th>Err</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in rows" :key="row.link.id">
            <td class="mono">{{ row.link.src }}→{{ row.link.dst }}</td>
            <td class="mono">{{ rate(row.link.capacity_mbps) }}</td>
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
            <td :class="{ 'text-bad': row.errors > 0 }">{{ row.errors }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>
