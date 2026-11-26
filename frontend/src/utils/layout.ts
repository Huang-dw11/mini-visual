import type { SRv6Policy, TopologyInfo } from '../types'

/** Neighbouring router of a node (hosts attach to exactly one router here). */
function routerNeighbour(topology: TopologyInfo, nodeId: string): string | null {
  for (const link of topology.links) {
    if (link.src === nodeId) return link.dst
    if (link.dst === nodeId) return link.src
  }
  return null
}

function nodeForSid(topology: TopologyInfo, sid: string): string | null {
  return (
    topology.nodes.find((node) => node.sids.includes(sid))?.id ?? null
  )
}

/**
 * h1 → r1 → [SID nodes] → r4 → h2 for the P1 policy.
 * Deduplicates adjacent repeats, so an encap node that equals the first SID
 * node does not produce a zero-length hop.
 */
export function policyNodePath(
  topology: TopologyInfo | null,
  policy: SRv6Policy | null,
): string[] {
  if (!topology || !policy) return []
  const path: string[] = [policy.src]
  const push = (id: string | null) => {
    if (id && path[path.length - 1] !== id) path.push(id)
  }

  const srcRouter = routerNeighbour(topology, policy.src)
  push(srcRouter ?? policy.src)
  for (const sid of policy.segment_list) {
    push(nodeForSid(topology, sid))
  }
  push(routerNeighbour(topology, policy.dst))
  push(policy.dst)
  return path
}

export function linkIdForPair(
  topology: TopologyInfo | null,
  a: string,
  b: string,
): string | null {
  if (!topology) return null
  const link = topology.links.find(
    (item) =>
      (item.src === a && item.dst === b) ||
      (item.src === b && item.dst === a),
  )
  return link?.id ?? null
}
