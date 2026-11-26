import type {
  Experiment,
  HealthResponse,
  LabEvent,
  TelemetrySnapshot,
  TopologyInfo,
} from '../types'

const BASE = '/api/v1'

export class ApiError extends Error {
  status: number
  code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  })
  if (!response.ok) {
    let code = `HTTP_${response.status}`
    let message = response.statusText
    try {
      const body = (await response.json()) as {
        error?: { code?: string; message?: string }
      }
      code = body.error?.code ?? code
      message = body.error?.message ?? message
    } catch {
      // keep the HTTP status text
    }
    throw new ApiError(response.status, code, message)
  }
  return (await response.json()) as T
}

export const api = {
  health: () => request<HealthResponse>('/health'),
  topology: () => request<TopologyInfo>('/topology'),
  experiments: () => request<Experiment[]>('/experiments'),
  experiment: (id: string) => request<Experiment>(`/experiments/${id}`),
  start: (id: string) =>
    request<Experiment>(`/experiments/${id}/start`, { method: 'POST' }),
  stop: (id: string) =>
    request<Experiment>(`/experiments/${id}/stop`, { method: 'POST' }),
  snapshot: (experimentId: string) =>
    request<TelemetrySnapshot>(
      `/telemetry/snapshot?experiment_id=${encodeURIComponent(experimentId)}`,
    ),
  events: (experimentId: string) =>
    request<LabEvent[]>(
      `/events?experiment_id=${encodeURIComponent(experimentId)}`,
    ),
}

export function telemetrySocketUrl(experimentId: string): string {
  const scheme = window.location.protocol === 'https:' ? 'wss' : 'ws'
  return `${scheme}://${window.location.host}/ws/telemetry?experiment_id=${encodeURIComponent(
    experimentId,
  )}`
}
