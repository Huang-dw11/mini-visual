<script setup lang="ts">
import { computed, ref } from 'vue'

import ClassChart from '../components/ClassChart.vue'
import LinkTable from '../components/LinkTable.vue'
import PathInspector from '../components/PathInspector.vue'
import TopologyCanvas from '../components/TopologyCanvas.vue'
import { useTelemetryStore } from '../stores/telemetry'
import type { OverlayMode } from '../types'

const store = useTelemetryStore()
const selectedPolicyId = ref<string | null>(null)
const overlay = ref<OverlayMode>('path')

const effectivePolicyId = computed(
  () => selectedPolicyId.value ?? store.activePolicy?.id ?? null,
)

const overlays: Array<{ id: OverlayMode; label: string; hint: string }> = [
  { id: 'health', label: 'Health', hint: '边颜色/线宽 = 利用率' },
  { id: 'cost', label: 'Cost', hint: '边颜色/线宽 = 链路 cost' },
  { id: 'path', label: 'Path', hint: '高亮选中 policy 的 SID 路径' },
]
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
          <div class="overlay-switch">
            <button
              v-for="item in overlays"
              :key="item.id"
              type="button"
              class="overlay-switch__btn"
              :class="{ 'overlay-switch__btn--active': overlay === item.id }"
              :title="item.hint"
              @click="overlay = item.id"
            >
              {{ item.label }}
            </button>
          </div>
        </header>
        <TopologyCanvas
          :topology="store.topology"
          :snapshot="store.snapshot"
          :selected-policy-id="effectivePolicyId"
          :overlay="overlay"
        />
      </section>

      <div class="topology-side">
        <PathInspector
          :topology="store.topology"
          :policies="store.policies"
          :snapshot="store.snapshot"
          :selected-id="effectivePolicyId"
          :actions="false"
          @select="selectedPolicyId = $event"
        />
        <LinkTable :topology="store.topology" :snapshot="store.snapshot" />
      </div>
    </div>

    <ClassChart
      :history="store.history"
      :classes="store.classes"
      metric="tx_mbps"
      title="Per-class throughput"
    />
  </div>
</template>
