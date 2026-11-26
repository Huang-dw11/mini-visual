import type { PathStatus, Severity, TopologyInfo } from '../types'

export function mbps(value: number | null | undefined): string {
  if (value === null || value === undefined) return '–'
  if (value >= 100) return `${value.toFixed(0)} Mbps`
  if (value >= 10) return `${value.toFixed(1)} Mbps`
  return `${value.toFixed(2)} Mbps`
}

export function pct(value: number | null | undefined): string {
  if (value === null || value === undefined) return '–'
  return `${(value * 100).toFixed(1)}%`
}

export function clock(ts: number): string {
  const date = new Date(ts)
  return date.toLocaleTimeString([], { hour12: false })
}

export function utilizationColor(utilization: number): string {
  if (utilization >= 0.8) return '#ef4444'
  if (utilization >= 0.5) return '#f59e0b'
  return '#3ecf8e'
}

export function statusColor(status: PathStatus): string {
  if (status === 'ok') return '#22c55e'
  if (status === 'degraded') return '#f59e0b'
  if (status === 'down') return '#ef4444'
  return '#707070'
}

export function severityColor(severity: Severity): string {
  if (severity === 'critical') return '#ef4444'
  if (severity === 'warning') return '#f59e0b'
  return '#60a5fa'
}

export function classColor(
  topology: TopologyInfo | null,
  classId: string | null | undefined,
): string {
  if (!topology || !classId) return '#3ecf8e'
  return (
    topology.qos_classes.find((item) => item.id === classId)?.color ?? '#3ecf8e'
  )
}

export function shortBytes(value: number | null | undefined): string {
  if (value === null || value === undefined) return '–'
  if (value >= 1024 * 1024) return `${(value / (1024 * 1024)).toFixed(1)} MiB`
  if (value >= 1024) return `${(value / 1024).toFixed(1)} KiB`
  return `${value} B`
}

export function withAlpha(hex: string, alpha: number): string {
  const normalized = hex.replace('#', '')
  if (normalized.length !== 6) return hex
  const red = parseInt(normalized.slice(0, 2), 16)
  const green = parseInt(normalized.slice(2, 4), 16)
  const blue = parseInt(normalized.slice(4, 6), 16)
  return `rgba(${red}, ${green}, ${blue}, ${alpha})`
}
