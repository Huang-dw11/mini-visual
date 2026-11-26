<script setup lang="ts">
import { computed } from 'vue'

import type {
  PathStats,
  SRv6Policy,
  TelemetrySnapshot,
  TopologyInfo,
} from '../types'
import { classColor, statusColor } from '../utils/format'

const props = defineProps<{
  topology: TopologyInfo | null
  policies: SRv6Policy[]
  snapshot: TelemetrySnapshot | null
  selectedId: string | null
}>()

const emit = defineEmits<{
  (event: 'select', id: string): void
}>()

const selected = computed<SRv6Policy | null>(
  () =>
    props.policies.find((item) => item.id === props.selectedId) ??
    props.policies[0] ??
    null,
)

const stats = computed<PathStats | null>(
  () =>
    props.snapshot?.paths.find(
      (item) => item.policy_id === selected.value?.id,
    ) ?? null,
)

const observed = computed(() => stats.value?.observed_segments ?? [])

const mismatch = computed(() => {
  const desired = selected.value?.segment_list ?? []
  const actual = observed.value
  return (
    desired.length !== actual.length ||
    desired.some((sid, index) => actual[index] !== sid)
  )
})

const accent = computed(() =>
  classColor(props.topology, selected.value?.class_id),
)

const statusText = computed(() => {
  if (!stats.value) return 'unknown'
  if (stats.value.status === 'ok') return 'ok'
  if (stats.value.status === 'degraded') return 'degraded'
  if (stats.value.status === 'down') return 'down'
  return 'unknown'
})
</script>

<template>
  <section class="panel">
    <header class="panel__head">
      <h2>SRv6 policy</h2>
      <span class="muted">{{ policies.length }} policy</span>
    </header>

    <div class="policy-tabs">
      <button
        v-for="policy in policies"
        :key="policy.id"
        type="button"
        class="policy-tab"
        :class="{ 'policy-tab--active': policy.id === selected?.id }"
        @click="emit('select', policy.id)"
      >
        <span class="dot" :style="{ background: classColor(topology, policy.class_id) }" />
        {{ policy.id }}
      </button>
    </div>

    <template v-if="selected">
      <div class="path-head">
        <div>
          <div class="path-title">{{ selected.name }}</div>
          <div class="mono muted">
            {{ selected.src }} → {{ selected.dst }} · {{ selected.mode }}
            <span v-if="selected.encap_node"> · encap @ {{ selected.encap_node }}</span>
          </div>
        </div>
        <span
          class="status-pill"
          :style="{
            color: statusColor(stats?.status ?? 'unknown'),
            borderColor: statusColor(stats?.status ?? 'unknown'),
          }"
        >
          {{ statusText }}
        </span>
      </div>

      <div class="path-metrics">
        <div>
          <span class="muted">latency</span>
          <strong>{{ stats?.latency_ms?.toFixed(2) ?? '–' }} ms</strong>
        </div>
        <div>
          <span class="muted">jitter</span>
          <strong>{{ stats?.jitter_ms?.toFixed(3) ?? '–' }} ms</strong>
        </div>
        <div>
          <span class="muted">loss</span>
          <strong>{{ stats?.loss_pct ?? '–' }}%</strong>
        </div>
      </div>

      <div class="sid-block">
        <div class="sid-label">desired segment list</div>
        <ol class="sid-list">
          <li v-for="(sid, index) in selected.segment_list" :key="`${sid}-${index}`">
            <span class="sid-index">{{ index + 1 }}</span>
            <span class="mono">{{ sid }}</span>
          </li>
        </ol>
      </div>

      <div class="sid-block">
        <div class="sid-label">
          observed
          <span v-if="mismatch" class="text-warn">· differs from desired</span>
        </div>
        <ol v-if="observed.length" class="sid-list">
          <li v-for="(sid, index) in observed" :key="`obs-${sid}-${index}`">
            <span class="sid-index">{{ index + 1 }}</span>
            <span class="mono">{{ sid }}</span>
          </li>
        </ol>
        <div v-else class="empty-inline">
          路由上没有 encap segment list（policy down 或实验未启动）
        </div>
      </div>

      <div class="path-foot mono muted">
        <span class="dot" :style="{ background: accent }" />
        class {{ selected.class_id }}
      </div>
    </template>
    <div v-else class="empty-inline">没有 SRv6 policy</div>
  </section>
</template>
