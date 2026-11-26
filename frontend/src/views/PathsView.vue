<script setup lang="ts">
import { ref } from 'vue'

import PathInspector from '../components/PathInspector.vue'
import { useTelemetryStore } from '../stores/telemetry'

const store = useTelemetryStore()
const selected = ref<string | null>(null)
</script>

<template>
  <div class="view">
    <div class="view__head">
      <div>
        <h1>Paths</h1>
        <p class="muted">
          desired segment list 来自配置；observed 来自 r1 上
          <code>ip -6 route get</code> 读到的 encap SID 栈。
        </p>
      </div>
    </div>

    <div class="overview-grid">
      <PathInspector
        :topology="store.topology"
        :policies="store.topology?.srv6_policies ?? []"
        :snapshot="store.snapshot"
        :selected-id="selected ?? store.primaryPolicy?.id ?? null"
        @select="selected = $event"
      />
      <section class="panel">
        <header class="panel__head"><h2>P1 note</h2></header>
        <div class="note-body">
          <p>
            这条 policy 是静态的：h1 的 h2 流量在 r1 被 SRv6 encap，
            segment list 为 <span class="mono">fd00:2::100 (End.X) → fd00:4::100 (End.DX6)</span>。
          </p>
          <p class="muted">
            P2 才做 policy CRUD、desired vs observed 差异高亮和按 class 权重选路；
            P1 只验证“配置 → 数据面 → 观测”这一条闭环。
          </p>
          <ul class="plain-list">
            <li>r2：End.X，把包转到 r4</li>
            <li>r4：End.DX6，弹出 SID 后交付给 h2</li>
            <li>underlay：OSPFv3 让 locator fd00:2::/64、fd00:4::/64 可达</li>
          </ul>
        </div>
      </section>
    </div>
  </div>
</template>
