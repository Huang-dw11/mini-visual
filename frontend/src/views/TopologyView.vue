<script setup lang="ts">
import { computed, ref } from 'vue'

import ClassChart from '../components/ClassChart.vue'
import LinkTable from '../components/LinkTable.vue'
import PathInspector from '../components/PathInspector.vue'
import TopologyCanvas from '../components/TopologyCanvas.vue'
import { useTelemetryStore } from '../stores/telemetry'

const store = useTelemetryStore()
const selectedPolicyId = ref<string | null>(null)

const effectivePolicyId = computed(
  () => selectedPolicyId.value ?? store.primaryPolicy?.id ?? null,
)

const voice = computed(() => store.voiceClass)
</script>

<template>
  <div class="view">
    <div class="view__head">
      <div>
        <h1>Topology</h1>
        <p class="muted">
          {{ store.topology?.name ?? 'lab-basic' }} · OSPFv3 underlay · SRv6 policy overlay
        </p>
      </div>
      <div class="view__badges">
        <span class="badge" :class="store.running ? 'badge--ok' : 'badge--idle'">
          {{ store.running ? 'running' : 'stopped' }}
        </span>
        <span class="badge" :class="store.wsState === 'open' ? 'badge--ok' : 'badge--warn'">
          ws {{ store.wsState }}
        </span>
      </div>
    </div>

    <div v-if="!store.supervisorOnline" class="degraded">
      <div>
        <strong>Supervisor 未运行</strong>
        <p class="muted">
          拓扑来自静态 lab-basic 元数据；遥测为空。启动 root supervisor 后点 Start：
        </p>
        <code>sudo env PATH=/usr/lib/frr:$PATH backend/.venv/bin/python netlab/scripts/run_topology.py</code>
      </div>
    </div>

    <div class="topology-grid">
      <section class="panel topology-panel">
        <header class="panel__head">
          <h2>Lab topology</h2>
          <span class="muted">4 routers · 2 hosts · 1 SRv6 policy</span>
        </header>
        <TopologyCanvas
          :topology="store.topology"
          :snapshot="store.snapshot"
          :selected-policy-id="effectivePolicyId"
        />
      </section>

      <div class="topology-side">
        <PathInspector
          :topology="store.topology"
          :policies="store.topology?.srv6_policies ?? []"
          :snapshot="store.snapshot"
          :selected-id="effectivePolicyId"
          @select="selectedPolicyId = $event"
        />
        <LinkTable :topology="store.topology" :snapshot="store.snapshot" />
      </div>
    </div>

    <ClassChart
      :history="store.history"
      :color="voice?.color ?? '#3ecf8e'"
      :rate-mbps="voice?.queue.rate_mbps ?? null"
      :ceil-mbps="voice?.queue.ceil_mbps ?? null"
      :title="voice ? `${voice.name} throughput` : 'Voice throughput'"
    />
  </div>
</template>
