<script setup lang="ts">
import EventList from '../components/EventList.vue'
import { useTelemetryStore } from '../stores/telemetry'

const store = useTelemetryStore()
</script>

<template>
  <div class="view">
    <div class="view__head">
      <div>
        <h1>Events</h1>
        <p class="muted">
          实验生命周期、拥塞、采集失败、SRv6 路径状态变化；时间倒序。
        </p>
      </div>
    </div>
    <EventList :events="store.latestEvents" title="All events" />
  </div>
</template>
