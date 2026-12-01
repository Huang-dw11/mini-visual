export type NodeKind = 'router' | 'host' | 'dc'

export interface TopoNode {
  id: string
  kind: NodeKind
  mgmt_ip: string | null
  sids: string[]
  role: string | null
  x: number | null
  y: number | null
}

export interface Link {
  id: string
  src: string
  dst: string
  capacity_mbps: number
  delay_ms: number
  jitter_ms: number
  loss_pct: number
  cost: number
}

export interface QueueParams {
  kind: 'htb' | 'hfsc' | 'tbf'
  rate_mbps: number | null
  ceil_mbps: number | null
  burst: string | null
  priority: number
  quantum: number | null
}

export interface QoSClass {
  id: string
  name: string
  dscp: number[]
  priority: number
  bandwidth_share: number
  queue: QueueParams
  color: string
  tc_classid: string | null
}

export interface SRv6Policy {
  id: string
  name: string
  src: string
  dst: string
  class_id: string
  segment_list: string[]
  mode: 'encap' | 'inline'
  active: boolean
  encap_node: string | null
}

export interface QoSAttachment {
  node: string
  link_id: string
  ifname: string
  parent: string
}

export interface TrafficFlow {
  src: string
  dst: string
  udp_port: number
  mbps: number
  packet_len: number
  class_id: string
}

export interface TopologyInfo {
  id: string
  name: string
  nodes: TopoNode[]
  links: Link[]
  qos_classes: QoSClass[]
  srv6_policies: SRv6Policy[]
  qos_attachment: QoSAttachment | null
  traffic_flows: TrafficFlow[]
  revision: number
}

export interface PolicyActivation {
  active: boolean
}

export type OverlayMode = 'health' | 'cost' | 'path'

export interface ApplyResult {
  applied: boolean
  revision: number
  supervisor_revision: number | null
  detail: string | null
}

export interface LinkStats {
  link_id: string
  rx_mbps: number
  tx_mbps: number
  utilization: number
  errors: number
}

export interface ClassStats {
  link_id: string
  class_id: string
  tx_mbps: number
  packets: number
  drops: number
  overlimits: number
  backlog_bytes: number
}

export type PathStatus = 'ok' | 'degraded' | 'down' | 'unknown'

export interface PathStats {
  policy_id: string
  latency_ms: number | null
  jitter_ms: number | null
  loss_pct: number | null
  observed_segments: string[] | null
  status: PathStatus
}

export type EventType =
  | 'link_down'
  | 'link_up'
  | 'congestion'
  | 'sla_violation'
  | 'policy_changed'
  | 'experiment_started'
  | 'experiment_stopped'
  | 'collector_error'

export type Severity = 'info' | 'warning' | 'critical'

export interface LabEvent {
  id: string
  ts: number
  type: EventType
  severity: Severity
  entity: string
  message: string
}

export interface TelemetrySnapshot {
  experiment_id: string
  ts: number
  links: LinkStats[]
  classes: ClassStats[]
  paths: PathStats[]
  events: LabEvent[]
}

export type ExperimentStatus =
  | 'created'
  | 'starting'
  | 'running'
  | 'stopping'
  | 'stopped'
  | 'error'

export interface Experiment {
  id: string
  name: string
  topology_id: string
  status: ExperimentStatus
  created_ts: number
  started_ts: number | null
  stopped_ts: number | null
  error: string | null
}

export interface SupervisorStatus {
  available: boolean
  running: boolean
  experiment_id: string | null
  uptime_s: number
  error: string | null
  traffic: boolean
}

export interface HealthResponse {
  status: 'ok' | 'degraded'
  service: string
  version: string
  topology_id: string
  supervisor: SupervisorStatus
}

export type WsMessage =
  | ({ type: 'telemetry' } & TelemetrySnapshot)
  | { type: 'status'; supervisor: SupervisorStatus }

export interface ClassSample {
  tx_mbps: number
  packets: number
  drops: number
  overlimits: number
  backlog_bytes: number
}

export interface HistoryPoint {
  ts: number
  classes: Record<string, ClassSample>
}
