<script setup lang="ts">
import { computed } from 'vue'

import type {
  PathStats,
  SRv6Policy,
  TelemetrySnapshot,
  TopologyInfo,
} from '../types'
import { classColor, mbps, pct, statusColor } from '../utils/format'
import { linkIdForPair, policyNodePath } from '../utils/layout'

const props = defineProps<{
  topology: TopologyInfo | null
  policies: SRv6Policy[]
  snapshot: TelemetrySnapshot | null
  selectedId: string | null
  busy?: boolean
  actions?: boolean
}>()

const emit = defineEmits<{
  (event: 'select', id: string): void
  (event: 'edit', policy: SRv6Policy): void
  (event: 'delete', policy: SRv6Policy): void
  (event: 'toggle', policy: SRv6Policy): void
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
  if (selected.value && !selected.value.active) return 'inactive'
  if (!stats.value) return 'unknown'
  return stats.value.status
})

const segments = computed(() => {
  const policy = selected.value
  if (!policy) return []
  const nodes = policyNodePath(props.topology, policy)
  const result = []
  for (let index = 0; index < nodes.length - 1; index += 1) {
    const linkId = linkIdForPair(props.topology, nodes[index], nodes[index + 1])
    const stat = props.snapshot?.links.find((item) => item.link_id === linkId)
    const link = props.topology?.links.find((item) => item.id === linkId)
    result.push({
      key: `${nodes[index]}-${nodes[index + 1]}`,
      from: nodes[index],
      to: nodes[index + 1],
      linkId,
      tx: stat?.tx_mbps ?? 0,
      utilization: stat?.utilization ?? 0,
      cost: link?.cost ?? null,
    })
  }
  return result
})

function onDelete(policy: SRv6Policy) {
  if (window.confirm(`Delete SRv6 policy ${policy.id}?`)) {
    emit('delete', policy)
  }
}
</script>

<template>
  <section class="panel">
    <header class="panel__head">
      <h2>SRv6 policy</h2>
      <span class="muted">{{ policies.length }} policies</span>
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
        <em v-if="!policy.active" class="muted">off</em>
      </button>
    </div>

    <template v-if="selected">
      <div class="path-head">
        <div>
          <div class="path-title">
            {{ selected.name }}
            <span v-if="!selected.active" class="badge badge--idle">inactive</span>
          </div>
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
          <span v-if="mismatch && selected.active" class="text-warn">· differs from desired</span>
        </div>
        <ol v-if="observed.length" class="sid-list">
          <li v-for="(sid, index) in observed" :key="`obs-${sid}-${index}`">
            <span class="sid-index">{{ index + 1 }}</span>
            <span class="mono">{{ sid }}</span>
          </li>
        </ol>
        <div v-else class="empty-inline">
          {{ selected.active
            ? '路由上没有 encap segment list（policy down 或实验未启动）'
            : 'policy 未激活；激活后才安装 encap 路由' }}
        </div>
      </div>

      <div class="sid-block">
        <div class="sid-label">per-segment link metrics</div>
        <div class="table-wrap">
          <table class="data-table data-table--compact">
            <thead>
              <tr>
                <th>Hop</th>
                <th>Link</th>
                <th>tx</th>
                <th>Util</th>
                <th>Cost</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="segment in segments" :key="segment.key">
                <td class="mono">{{ segment.from }}→{{ segment.to }}</td>
                <td class="mono">{{ segment.linkId ?? '–' }}</td>
                <td class="mono">{{ mbps(segment.tx) }}</td>
                <td class="mono">{{ pct(segment.utilization) }}</td>
                <td class="mono">{{ segment.cost ?? '–' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div class="path-actions">
        <template v-if="actions !== false">
          <button type="button" class="btn" :disabled="busy" @click="emit('edit', selected)">
            Edit
          </button>
          <button
            type="button"
            class="btn"
            :disabled="busy"
            @click="emit('toggle', selected)"
          >
            {{ selected.active ? 'Deactivate' : 'Activate' }}
          </button>
          <button
            type="button"
            class="btn btn--danger"
            :disabled="busy"
            @click="onDelete(selected)"
          >
            Delete
          </button>
        </template>
        <span class="path-foot mono muted">
          <span class="dot" :style="{ background: accent }" />
          class {{ selected.class_id }}
        </span>
      </div>
    </template>
    <div v-else class="empty-inline">没有 SRv6 policy</div>
  </section>
</template>
