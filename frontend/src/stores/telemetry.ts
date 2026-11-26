import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { ApiError, api, telemetrySocketUrl } from '../api/client'
import type {
  Experiment,
  HealthResponse,
  HistoryPoint,
  LabEvent,
  QoSClass,
  SRv6Policy,
  TelemetrySnapshot,
  TopologyInfo,
  WsMessage,
} from '../types'

type WsState = 'idle' | 'connecting' | 'open' | 'closed' | 'error'

const HISTORY_LIMIT = 60
const EVENT_LIMIT = 100

function messageOf(error: unknown): string {
  if (error instanceof ApiError) return `${error.code}: ${error.message}`
  if (error instanceof Error) return error.message
  return String(error)
}

export const useTelemetryStore = defineStore('telemetry', () => {
  const health = ref<HealthResponse | null>(null)
  const topology = ref<TopologyInfo | null>(null)
  const experiments = ref<Experiment[]>([])
  const activeId = ref('exp-lab-basic')
  const snapshot = ref<TelemetrySnapshot | null>(null)
  const history = ref<HistoryPoint[]>([])
  const events = ref<LabEvent[]>([])
  const wsState = ref<WsState>('idle')
  const error = ref<string | null>(null)
  const busy = ref(false)

  const activeExperiment = computed<Experiment | null>(
    () => experiments.value.find((item) => item.id === activeId.value) ?? null,
  )
  const supervisorOnline = computed(
    () => health.value?.supervisor.available ?? false,
  )
  const starting = computed(() => activeExperiment.value?.status === 'starting')
  const running = computed(
    () =>
      activeExperiment.value?.status === 'running' ||
      health.value?.supervisor.running === true,
  )
  const voiceClass = computed<QoSClass | null>(
    () => topology.value?.qos_classes[0] ?? null,
  )
  const primaryPolicy = computed<SRv6Policy | null>(
    () => topology.value?.srv6_policies[0] ?? null,
  )
  const latestEvents = computed(() =>
    [...events.value].sort((a, b) => b.ts - a.ts),
  )

  let socket: WebSocket | null = null
  let retryTimer: ReturnType<typeof setTimeout> | null = null
  let desiredOpen = false

  function replaceExperiment(updated: Experiment) {
    const index = experiments.value.findIndex((item) => item.id === updated.id)
    if (index >= 0) experiments.value[index] = updated
    else experiments.value.push(updated)
  }

  function addEvents(incoming: LabEvent[]) {
    if (incoming.length === 0) return
    const known = new Set(events.value.map((event) => event.id))
    const fresh = incoming.filter((event) => !known.has(event.id))
    if (fresh.length === 0) return
    events.value = [...events.value, ...fresh]
      .sort((a, b) => a.ts - b.ts)
      .slice(-EVENT_LIMIT)
  }

  function applySnapshot(next: TelemetrySnapshot) {
    if (next.experiment_id !== activeId.value) return
    snapshot.value = next
    addEvents(next.events)

    const voice = next.classes.find(
      (item) => item.class_id === voiceClass.value?.id,
    )
    if (!voice) return
    const point: HistoryPoint = {
      ts: next.ts,
      voice_mbps: voice.tx_mbps,
      drops: voice.drops,
      backlog_bytes: voice.backlog_bytes,
    }
    const last = history.value[history.value.length - 1]
    if (last && Math.floor(last.ts / 1000) === Math.floor(point.ts / 1000)) {
      // The initial fetch and the first WebSocket frame can share a second.
      history.value[history.value.length - 1] = point
      return
    }
    history.value = [...history.value, point].slice(-HISTORY_LIMIT)
  }

  function handleMessage(raw: string) {
    let message: WsMessage
    try {
      message = JSON.parse(raw) as WsMessage
    } catch {
      return
    }
    if (message.type === 'status') {
      if (health.value) health.value.supervisor = message.supervisor
      return
    }
    applySnapshot(message)
  }

  function connect() {
    desiredOpen = true
    if (
      socket &&
      (socket.readyState === WebSocket.OPEN ||
        socket.readyState === WebSocket.CONNECTING)
    ) {
      return
    }
    wsState.value = 'connecting'
    const ws = new WebSocket(telemetrySocketUrl(activeId.value))
    socket = ws
    ws.onopen = () => {
      // The server sends a status message and the latest snapshot (if any)
      // immediately; the 1 Hz hub covers everything after that.
      wsState.value = 'open'
    }
    ws.onmessage = (event) => handleMessage(String(event.data))
    ws.onerror = () => {
      wsState.value = 'error'
    }
    ws.onclose = () => {
      socket = null
      wsState.value = 'closed'
      if (desiredOpen) {
        retryTimer = setTimeout(connect, 2000)
      }
    }
  }

  function disconnect() {
    desiredOpen = false
    if (retryTimer !== null) {
      clearTimeout(retryTimer)
      retryTimer = null
    }
    socket?.close()
    socket = null
    wsState.value = 'idle'
  }

  async function bootstrap() {
    error.value = null
    try {
      // Health first: it also reconciles experiment status with the supervisor.
      const healthResult = await api.health()
      const [topologyResult, experimentList, eventList] = await Promise.all([
        api.topology(),
        api.experiments(),
        api.events(activeId.value),
      ])
      health.value = healthResult
      topology.value = topologyResult
      experiments.value = experimentList
      events.value = eventList.slice(-EVENT_LIMIT)
      if (
        experimentList.length > 0 &&
        !experimentList.some((item) => item.id === activeId.value)
      ) {
        activeId.value = experimentList[0].id
      }
      if (healthResult.supervisor.running) {
        connect()
      }
    } catch (err) {
      error.value = messageOf(err)
    }
  }

  async function refreshHealth() {
    try {
      const healthResult = await api.health()
      const experimentList = await api.experiments()
      health.value = healthResult
      if (experimentList.length > 0) {
        experiments.value = experimentList
        if (!experimentList.some((item) => item.id === activeId.value)) {
          activeId.value = experimentList[0].id
        }
      }
      // Recover if the supervisor was started/stopped outside this page.
      if (healthResult.supervisor.running) connect()
      else disconnect()
    } catch (err) {
      error.value = messageOf(err)
    }
  }

  async function startExperiment() {
    busy.value = true
    error.value = null
    history.value = []
    if (activeExperiment.value) activeExperiment.value.status = 'starting'
    try {
      replaceExperiment(await api.start(activeId.value))
      await refreshHealth()
      connect()
    } catch (err) {
      error.value = messageOf(err)
      await refreshHealth()
    } finally {
      busy.value = false
    }
  }

  async function stopExperiment() {
    busy.value = true
    error.value = null
    if (activeExperiment.value) activeExperiment.value.status = 'stopping'
    try {
      replaceExperiment(await api.stop(activeId.value))
      disconnect()
      await refreshHealth()
    } catch (err) {
      error.value = messageOf(err)
      await refreshHealth()
    } finally {
      busy.value = false
    }
  }

  return {
    health,
    topology,
    experiments,
    activeId,
    snapshot,
    history,
    events,
    wsState,
    error,
    busy,
    activeExperiment,
    supervisorOnline,
    starting,
    running,
    voiceClass,
    primaryPolicy,
    latestEvents,
    bootstrap,
    refreshHealth,
    startExperiment,
    stopExperiment,
    connect,
    disconnect,
  }
})
