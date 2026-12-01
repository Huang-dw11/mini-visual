import { describe, expect, it } from 'vitest'

import type { TopologyInfo } from '../types'
import { linkIdForPair, policyNodePath } from './layout'

const topology: TopologyInfo = {
  id: 'lab-basic',
  name: 'test',
  nodes: [
    { id: 'h1', kind: 'host', mgmt_ip: null, sids: [], role: 'ce', x: 0, y: 0 },
    { id: 'r1', kind: 'router', mgmt_ip: null, sids: [], role: 'pe', x: 1, y: 0 },
    {
      id: 'r2',
      kind: 'router',
      mgmt_ip: null,
      sids: ['fd00:2::100'],
      role: 'p',
      x: 2,
      y: 0,
    },
    {
      id: 'r4',
      kind: 'router',
      mgmt_ip: null,
      sids: ['fd00:4::100'],
      role: 'pe',
      x: 3,
      y: 0,
    },
    { id: 'h2', kind: 'host', mgmt_ip: null, sids: [], role: 'ce', x: 4, y: 0 },
  ],
  links: [
    { id: 'h1-r1', src: 'h1', dst: 'r1', capacity_mbps: 10, delay_ms: 0, jitter_ms: 0, loss_pct: 0, cost: 10 },
    { id: 'r1-r2', src: 'r1', dst: 'r2', capacity_mbps: 100, delay_ms: 0, jitter_ms: 0, loss_pct: 0, cost: 10 },
    { id: 'r2-r4', src: 'r2', dst: 'r4', capacity_mbps: 100, delay_ms: 0, jitter_ms: 0, loss_pct: 0, cost: 10 },
    { id: 'r4-h2', src: 'r4', dst: 'h2', capacity_mbps: 100, delay_ms: 0, jitter_ms: 0, loss_pct: 0, cost: 10 },
  ],
  qos_classes: [],
  qos_attachment: null,
  traffic_flows: [],
  revision: 0,
  srv6_policies: [
    {
      id: 'voice-primary',
      name: 'voice',
      src: 'h1',
      dst: 'h2',
      class_id: 'voice',
      segment_list: ['fd00:2::100', 'fd00:4::100'],
      mode: 'encap',
      active: true,
      encap_node: 'r1',
    },
  ],
}

describe('policyNodePath', () => {
  it('derives host → PE → SID nodes → PE → host', () => {
    expect(policyNodePath(topology, topology.srv6_policies[0])).toEqual([
      'h1',
      'r1',
      'r2',
      'r4',
      'h2',
    ])
  })

  it('returns an empty path without a policy', () => {
    expect(policyNodePath(topology, null)).toEqual([])
  })
})

describe('linkIdForPair', () => {
  it('matches either direction', () => {
    expect(linkIdForPair(topology, 'r2', 'r4')).toBe('r2-r4')
    expect(linkIdForPair(topology, 'r4', 'r2')).toBe('r2-r4')
    expect(linkIdForPair(topology, 'r1', 'r4')).toBeNull()
  })
})
