<script setup lang="ts">
import { computed } from 'vue'

import ClassChart from '../components/ClassChart.vue'
import { useTelemetryStore } from '../stores/telemetry'
import { mbps, shortBytes } from '../utils/format'

const store = useTelemetryStore()

const voiceStats = computed(() => {
  const id = store.voiceClass?.id
  return store.snapshot?.classes.find((item) => item.class_id === id) ?? null
})

const classes = computed(() => store.topology?.qos_classes ?? [])
</script>

<template>
  <div class="view">
    <div class="view__head">
      <div>
        <h1>QoS</h1>
        <p class="muted">
          配置层（期望）与链路层（实测）分开展示；P1 只有 voice 一个 HTB class。
        </p>
      </div>
    </div>

    <section class="panel">
      <header class="panel__head">
        <h2>Configured classes</h2>
        <span class="muted">HTB on h1-eth0 · UDP/5004 → voice</span>
      </header>
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>Class</th>
              <th>DSCP</th>
              <th>Prio</th>
              <th>Share</th>
              <th>rate</th>
              <th>ceil</th>
              <th>tc classid</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in classes" :key="item.id">
              <td>
                <span class="dot" :style="{ background: item.color }" />
                {{ item.name }}
              </td>
              <td class="mono">{{ item.dscp.join(', ') || '–' }}</td>
              <td>{{ item.priority }}</td>
              <td>{{ (item.bandwidth_share * 100).toFixed(0) }}%</td>
              <td>{{ mbps(item.queue.rate_mbps) }}</td>
              <td>{{ mbps(item.queue.ceil_mbps) }}</td>
              <td class="mono">{{ item.tc_classid ?? '–' }}</td>
            </tr>
            <tr v-if="classes.length === 0">
              <td colspan="7" class="muted">没有 class 配置</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <div class="stat-grid">
      <div class="panel stat">
        <span class="muted">voice egress</span>
        <strong>{{ mbps(voiceStats?.tx_mbps) }}</strong>
        <span class="mono muted">HTB leaf 5:10 on h1-eth0</span>
      </div>
      <div class="panel stat">
        <span class="muted">packets</span>
        <strong>{{ voiceStats?.packets ?? 0 }}</strong>
        <span class="mono muted">cumulative</span>
      </div>
      <div class="panel stat">
        <span class="muted">drops / overlimits</span>
        <strong>{{ voiceStats?.drops ?? 0 }} / {{ voiceStats?.overlimits ?? 0 }}</strong>
        <span class="mono muted">tc -s class</span>
      </div>
      <div class="panel stat">
        <span class="muted">backlog</span>
        <strong>{{ shortBytes(voiceStats?.backlog_bytes) }}</strong>
        <span class="mono muted">queue depth</span>
      </div>
    </div>

    <ClassChart
      :history="store.history"
      :color="store.voiceClass?.color ?? '#3ecf8e'"
      :rate-mbps="store.voiceClass?.queue.rate_mbps ?? null"
      :ceil-mbps="store.voiceClass?.queue.ceil_mbps ?? null"
      :title="store.voiceClass ? `${store.voiceClass.name} throughput` : 'Voice throughput'"
    />

    <p class="muted view__foot">
      注意：空闲链路上 voice 和 bulk 都能跑满；QoS 的效果要在拥塞时才可见。
      P1 的演示流量是 8 Mbps UDP，接入链路 10 Mbps，因此 h1-r1 接近 80% 利用率。
    </p>
  </div>
</template>
