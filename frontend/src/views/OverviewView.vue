<script setup lang="ts">
import { computed } from 'vue'

import ClassChart from '../components/ClassChart.vue'
import EventList from '../components/EventList.vue'
import LinkTable from '../components/LinkTable.vue'
import { useTelemetryStore } from '../stores/telemetry'
import { mbps, pct } from '../utils/format'

const store = useTelemetryStore()

const voiceStats = computed(() => {
  const id = store.voiceClass?.id
  return store.snapshot?.classes.find((item) => item.class_id === id) ?? null
})

const primaryPath = computed(
  () => store.snapshot?.paths[0] ?? null,
)

const accessLink = computed(() =>
  store.snapshot?.links.find((item) => item.link_id === 'h1-r1') ?? null,
)

const accessCapacity = computed(
  () =>
    store.topology?.links.find((item) => item.id === 'h1-r1')
      ?.capacity_mbps ?? 0,
)

const latest = computed(
  () => store.snapshot?.ts ?? store.activeExperiment?.started_ts ?? null,
)
</script>

<template>
  <div class="view">
    <div class="view__head">
      <div>
        <h1>Overview</h1>
        <p class="muted">P1 vertical slice · 4 routers + 2 hosts</p>
      </div>
    </div>

    <div class="stat-grid">
      <div class="panel stat">
        <span class="muted">experiment</span>
        <strong>{{ store.activeExperiment?.status ?? '–' }}</strong>
        <span class="mono muted">{{ store.activeExperiment?.id ?? '–' }}</span>
      </div>
      <div class="panel stat">
        <span class="muted">voice throughput</span>
        <strong>{{ mbps(voiceStats?.tx_mbps) }}</strong>
        <span class="mono muted">drops {{ voiceStats?.drops ?? 0 }} · overlimits {{ voiceStats?.overlimits ?? 0 }}</span>
      </div>
      <div class="panel stat">
        <span class="muted">access link h1-r1</span>
        <strong>{{ pct(accessLink?.utilization) }}</strong>
        <span class="mono muted">{{ mbps(accessLink?.tx_mbps) }} / {{ mbps(accessCapacity) }}</span>
      </div>
      <div class="panel stat">
        <span class="muted">path latency</span>
        <strong>{{ primaryPath?.latency_ms?.toFixed(2) ?? '–' }} ms</strong>
        <span class="mono muted">status {{ primaryPath?.status ?? 'unknown' }}</span>
      </div>
    </div>

    <div v-if="!store.supervisorOnline" class="degraded">
      <div>
        <strong>Supervisor 未运行</strong>
        <p class="muted">
          拓扑可以显示，但遥测为空。在实验 VM 内以 root 启动：
        </p>
        <code>sudo env PATH=/usr/lib/frr:$PATH backend/.venv/bin/python netlab/scripts/run_topology.py</code>
        <p class="muted">
          无 root 时可用合成数据：
          <code>backend/.venv/bin/python netlab/scripts/mock_supervisor.py</code>
        </p>
      </div>
    </div>

    <div class="overview-grid">
      <ClassChart
        :history="store.history"
        :color="store.voiceClass?.color ?? '#3ecf8e'"
        :rate-mbps="store.voiceClass?.queue.rate_mbps ?? null"
        :ceil-mbps="store.voiceClass?.queue.ceil_mbps ?? null"
        :title="store.voiceClass ? `${store.voiceClass.name} throughput` : 'Voice throughput'"
      />
      <EventList :events="store.latestEvents" :limit="6" title="Recent events" />
    </div>

    <LinkTable :topology="store.topology" :snapshot="store.snapshot" />

    <p v-if="latest" class="muted mono view__foot">
      last snapshot {{ new Date(latest).toLocaleTimeString() }} · 1 Hz
    </p>
  </div>
</template>
