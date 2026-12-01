<script setup lang="ts">
import { computed, ref } from 'vue'

import PathInspector from '../components/PathInspector.vue'
import PolicyForm from '../components/PolicyForm.vue'
import { useTelemetryStore } from '../stores/telemetry'
import type { SRv6Policy } from '../types'

const store = useTelemetryStore()
const selected = ref<string | null>(null)
const formOpen = ref(false)
const editing = ref<SRv6Policy | null>(null)

const selectedId = computed(
  () => selected.value ?? store.activePolicy?.id ?? store.primaryPolicy?.id ?? null,
)

function openNew() {
  editing.value = null
  formOpen.value = true
}

function openEdit(policy: SRv6Policy) {
  editing.value = policy
  formOpen.value = true
}

async function save(payload: SRv6Policy) {
  const ok = await store.savePolicy(payload, editing.value === null)
  if (ok) {
    formOpen.value = false
    selected.value = payload.id
  }
}

async function remove(policy: SRv6Policy) {
  const ok = await store.deletePolicy(policy.id)
  if (ok && selected.value === policy.id) selected.value = null
}

async function toggle(policy: SRv6Policy) {
  await store.setPolicyActive(policy.id, !policy.active)
}
</script>

<template>
  <div class="view">
    <div class="view__head">
      <div>
        <h1>Paths</h1>
        <p class="muted">
          desired segment list 来自配置；observed 来自 encap 节点上
          <code>ip -6 route get</code> 读到的 encap SID 栈。
        </p>
      </div>
      <div class="view__badges">
        <button type="button" class="btn" :disabled="store.saving" @click="store.applyTopology()">
          Re-apply
        </button>
        <button type="button" class="btn btn--primary" :disabled="store.saving" @click="openNew">
          New policy
        </button>
      </div>
    </div>

    <div v-if="!store.supervisorOnline" class="degraded">
      <div>
        <strong>Supervisor 未运行</strong>
        <p class="muted">
          policy 可以编辑并持久化到 <code>data/lab_state.json</code>；
          启动 supervisor 后会自动同步，或用 Re-apply 手动推送。
        </p>
      </div>
    </div>

    <PolicyForm
      v-if="formOpen"
      :initial="editing"
      :nodes="store.topology?.nodes ?? []"
      :links="store.topology?.links ?? []"
      :classes="store.classes"
      :policies="store.policies"
      :busy="store.saving"
      @save="save"
      @cancel="formOpen = false"
    />

    <div class="overview-grid">
      <PathInspector
        :topology="store.topology"
        :policies="store.policies"
        :snapshot="store.snapshot"
        :selected-id="selectedId"
        :busy="store.saving"
        @select="selected = $event"
        @edit="openEdit"
        @delete="remove"
        @toggle="toggle"
      />
      <section class="panel">
        <header class="panel__head"><h2>How to read this</h2></header>
        <div class="note-body">
          <p>
            激活一条 policy 会原子地撤销同一 encap 节点、同一目的地址上的竞争
            policy，然后安装新的 encap 路由，并记录 <code>policy_changed</code>
            事件。
          </p>
          <ul class="plain-list">
            <li>desired：配置的 segment list</li>
            <li>observed：encap 节点路由里实际的 SID 栈</li>
            <li>mismatch：observed 与 desired 不同 → status degraded</li>
            <li>per-segment：沿节点路径展示每条链路的 tx/利用率/cost</li>
          </ul>
          <p class="muted">
            P2 不做自动重路由；拥塞→越界→自动切换留到 P3。
          </p>
        </div>
      </section>
    </div>
  </div>
</template>
