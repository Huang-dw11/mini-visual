<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted } from 'vue'
import { RouterLink, RouterView } from 'vue-router'

import { useTelemetryStore } from './stores/telemetry'

const store = useTelemetryStore()
let healthTimer: ReturnType<typeof setInterval> | null = null

const nav = [
  { to: '/topology', label: 'Topology' },
  { to: '/overview', label: 'Overview' },
  { to: '/paths', label: 'Paths' },
  { to: '/qos', label: 'QoS' },
  { to: '/events', label: 'Events' },
]

const canStart = computed(
  () => store.supervisorOnline && !store.running && !store.busy,
)
const canStop = computed(() => store.running && !store.busy)

onMounted(() => {
  void store.bootstrap()
  healthTimer = setInterval(() => void store.refreshHealth(), 5000)
})

onBeforeUnmount(() => {
  if (healthTimer !== null) clearInterval(healthTimer)
  store.disconnect()
})
</script>

<template>
  <div class="app">
    <header class="topbar">
      <div class="brand">
        <span class="brand__mark">MV</span>
        <div class="brand__text">
          <strong>Mini-Visual</strong>
          <span class="muted">SRv6 QoS lab</span>
        </div>
      </div>

      <nav class="nav">
        <RouterLink
          v-for="item in nav"
          :key="item.to"
          :to="item.to"
          class="nav__link"
        >
          {{ item.label }}
        </RouterLink>
      </nav>

      <div class="topbar__actions">
        <span
          class="pill"
          :class="store.supervisorOnline ? 'pill--ok' : 'pill--bad'"
          :title="store.health?.supervisor.error ?? ''"
        >
          <i class="dot" />
          supervisor {{ store.supervisorOnline ? 'online' : 'offline' }}
        </span>
        <span class="pill" :class="store.running ? 'pill--ok' : 'pill--idle'">
          exp {{ store.activeExperiment?.status ?? 'unknown' }}
        </span>
        <button
          type="button"
          class="btn btn--primary"
          :disabled="!canStart"
          @click="store.startExperiment()"
        >
          {{ store.starting ? 'Starting…' : 'Start' }}
        </button>
        <button
          type="button"
          class="btn"
          :disabled="!canStop"
          @click="store.stopExperiment()"
        >
          Stop
        </button>
      </div>
    </header>

    <div v-if="store.error" class="alert">
      <span>{{ store.error }}</span>
      <button type="button" class="alert__close" @click="store.error = null">
        ×
      </button>
    </div>

    <main class="main">
      <RouterView />
    </main>
  </div>
</template>
