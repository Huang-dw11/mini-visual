<script setup lang="ts">
import { computed } from 'vue'

import type { LabEvent } from '../types'
import { clock, severityColor } from '../utils/format'

const props = defineProps<{
  events: LabEvent[]
  limit?: number
  title?: string
}>()

const rows = computed(() => {
  const sorted = [...props.events].sort((a, b) => b.ts - a.ts)
  return props.limit ? sorted.slice(0, props.limit) : sorted
})
</script>

<template>
  <section class="panel">
    <header class="panel__head">
      <h2>{{ title ?? 'Events' }}</h2>
      <span class="muted">{{ events.length }} total</span>
    </header>
    <ul v-if="rows.length" class="event-list">
      <li v-for="event in rows" :key="event.id" class="event">
        <span
          class="event__dot"
          :style="{ background: severityColor(event.severity) }"
        />
        <span class="mono muted event__time">{{ clock(event.ts) }}</span>
        <span class="event__type mono">{{ event.type }}</span>
        <span class="event__entity mono">{{ event.entity }}</span>
        <span class="event__message">{{ event.message }}</span>
      </li>
    </ul>
    <div v-else class="empty-inline">暂无事件</div>
  </section>
</template>
