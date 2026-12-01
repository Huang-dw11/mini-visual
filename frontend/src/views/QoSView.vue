<script setup lang="ts">
import { computed, ref } from 'vue'

import ClassChart from '../components/ClassChart.vue'
import ClassForm from '../components/ClassForm.vue'
import { useTelemetryStore } from '../stores/telemetry'
import type { QoSClass } from '../types'
import { mbps, shortBytes } from '../utils/format'

const store = useTelemetryStore()
const formOpen = ref(false)
const editing = ref<QoSClass | null>(null)

const classes = computed(() => store.classes)
const flows = computed(() => store.topology?.traffic_flows ?? [])
const attachment = computed(() => store.topology?.qos_attachment ?? null)

const liveStats = computed(
  () =>
    new Map(
      (store.snapshot?.classes ?? []).map((item) => [item.class_id, item]),
    ),
)

const shareSum = computed(() =>
  classes.value.reduce((sum, item) => sum + item.bandwidth_share, 0),
)

function openNew() {
  editing.value = null
  formOpen.value = true
}

function openEdit(item: QoSClass) {
  editing.value = item
  formOpen.value = true
}

async function save(payload: QoSClass) {
  const ok = await store.saveClass(payload, editing.value === null)
  if (ok) formOpen.value = false
}

async function remove(item: QoSClass) {
  if (!window.confirm(`Delete QoS class ${item.id}?`)) return
  await store.deleteClass(item.id)
}
</script>

<template>
  <div class="view">
    <div class="view__head">
      <div>
        <h1>QoS</h1>
        <p class="muted">
          配置层（期望）与链路层（实测）分开展示；DSCP 由 iperf3 打标，
          <code>tc flower ip_tos</code> 分类到 HTB leaf。
        </p>
      </div>
      <div class="view__badges">
        <button type="button" class="btn" :disabled="store.saving" @click="store.applyTopology()">
          Re-apply
        </button>
        <button type="button" class="btn btn--primary" :disabled="store.saving" @click="openNew">
          New class
        </button>
      </div>
    </div>

    <ClassForm
      v-if="formOpen"
      :initial="editing"
      :busy="store.saving"
      @save="save"
      @cancel="formOpen = false"
    />

    <section class="panel">
      <header class="panel__head">
        <h2>Configured classes</h2>
        <span class="muted">
          HTB on {{ attachment?.node }}/{{ attachment?.ifname }} ·
          parent {{ attachment?.parent }} · share sum
          <strong :class="{ 'text-bad': shareSum > 1.0001 }">
            {{ (shareSum * 100).toFixed(0) }}%
          </strong>
        </span>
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
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in classes" :key="item.id">
              <td>
                <span class="dot" :style="{ background: item.color }" />
                {{ item.name }}
                <span class="mono muted">{{ item.id }}</span>
              </td>
              <td class="mono">{{ item.dscp.join(', ') || '–' }}</td>
              <td>{{ item.queue.priority }}</td>
              <td>{{ (item.bandwidth_share * 100).toFixed(0) }}%</td>
              <td>{{ mbps(item.queue.rate_mbps) }}</td>
              <td>{{ mbps(item.queue.ceil_mbps) }}</td>
              <td class="mono">{{ item.tc_classid ?? '–' }}</td>
              <td class="row-actions">
                <button type="button" class="btn btn--ghost" :disabled="store.saving" @click="openEdit(item)">
                  Edit
                </button>
                <button type="button" class="btn btn--ghost btn--danger" :disabled="store.saving" @click="remove(item)">
                  Delete
                </button>
              </td>
            </tr>
            <tr v-if="classes.length === 0">
              <td colspan="8" class="muted">没有 class 配置</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section class="panel">
      <header class="panel__head">
        <h2>Demo flows</h2>
        <span class="muted">iperf3 UDP · DSCP from the bound class</span>
      </header>
      <div class="table-wrap">
        <table class="data-table data-table--compact">
          <thead>
            <tr>
              <th>Flow</th>
              <th>Port</th>
              <th>Offered</th>
              <th>Packet</th>
              <th>Class</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="flow in flows" :key="`${flow.src}-${flow.udp_port}`">
              <td class="mono">{{ flow.src }} → {{ flow.dst }}</td>
              <td class="mono">{{ flow.udp_port }}</td>
              <td class="mono">{{ mbps(flow.mbps) }}</td>
              <td class="mono">{{ flow.packet_len }} B</td>
              <td class="mono">{{ flow.class_id }}</td>
            </tr>
            <tr v-if="flows.length === 0">
              <td colspan="5" class="muted">没有演示流量</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <div class="stat-grid">
      <div v-for="item in classes" :key="item.id" class="panel stat">
        <span class="muted">
          <span class="dot" :style="{ background: item.color }" />
          {{ item.id }} egress
        </span>
        <strong>{{ mbps(liveStats.get(item.id)?.tx_mbps ?? 0) }}</strong>
        <span class="mono muted">
          drops {{ liveStats.get(item.id)?.drops ?? 0 }} ·
          overlimits {{ liveStats.get(item.id)?.overlimits ?? 0 }} ·
          backlog {{ shortBytes(liveStats.get(item.id)?.backlog_bytes ?? 0) }}
        </span>
      </div>
    </div>

    <ClassChart
      :history="store.history"
      :classes="classes"
      metric="tx_mbps"
      title="Per-class throughput"
    />
    <ClassChart
      :history="store.history"
      :classes="classes"
      metric="backlog_bytes"
      title="Per-class backlog"
    />

    <p class="muted view__foot">
      注意：空闲链路上 voice 和 bulk 都能跑满；QoS 的效果要在拥塞时才可见。
      三条演示流合计 24 Mbps，h1-r1 接入链路 10 Mbps，因此 HTB 会按 class
      rate 分配并产生 backlog/丢包。修改 rate/ceil 立即生效；修改 DSCP 后
      现有 iperf3 流仍用旧标记，需要 stop/start 实验才会重新打标。
    </p>
  </div>
</template>
