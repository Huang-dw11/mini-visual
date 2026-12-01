import type {
  ApplyResult,
  Experiment,
  HealthResponse,
  LabEvent,
  PolicyActivation,
  QoSClass,
  SRv6Policy,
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
  if (response.status === 204) return undefined as T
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
  applyTopology: () =>
    request<ApplyResult>('/topology/apply', { method: 'POST' }),

  classes: () => request<QoSClass[]>('/qos/classes'),
  createClass: (payload: QoSClass) =>
    request<QoSClass>('/qos/classes', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateClass: (id: string, payload: QoSClass) =>
    request<QoSClass>(`/qos/classes/${encodeURIComponent(id)}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  deleteClass: (id: string) =>
    request<void>(`/qos/classes/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    }),

  policies: () => request<SRv6Policy[]>('/srv6/policies'),
  createPolicy: (payload: SRv6Policy) =>
    request<SRv6Policy>('/srv6/policies', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updatePolicy: (id: string, payload: SRv6Policy) =>
    request<SRv6Policy>(`/srv6/policies/${encodeURIComponent(id)}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  deletePolicy: (id: string) =>
    request<void>(`/srv6/policies/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    }),
  activatePolicy: (id: string, payload: PolicyActivation) =>
    request<SRv6Policy>(
      `/srv6/policies/${encodeURIComponent(id)}/activate`,
      { method: 'POST', body: JSON.stringify(payload) },
    ),
}

export function telemetrySocketUrl(experimentId: string): string {
  const scheme = window.location.protocol === 'https:' ? 'wss' : 'ws'
  return `${scheme}://${window.location.host}/ws/telemetry?experiment_id=${encodeURIComponent(
    experimentId,
  )}`
}
