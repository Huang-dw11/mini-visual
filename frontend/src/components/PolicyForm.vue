<script setup lang="ts">
import { computed, reactive, watch } from 'vue'

import type { Link, QoSClass, SRv6Policy, TopoNode } from '../types'

const props = defineProps<{
  initial: SRv6Policy | null
  nodes: TopoNode[]
  links: Link[]
  classes: QoSClass[]
  policies: SRv6Policy[]
  busy?: boolean
}>()

const emit = defineEmits<{
  (event: 'save', payload: SRv6Policy): void
  (event: 'cancel'): void
}>()

const form = reactive({
  id: '',
  name: '',
  src: 'h1',
  dst: 'h2',
  class_id: 'voice',
  encap_node: 'r1',
  mode: 'encap' as 'encap' | 'inline',
  active: true,
  segments: [] as string[],
})

const editing = computed(() => props.initial !== null)
const routers = computed(() => props.nodes.filter((node) => node.kind === 'router'))
const hosts = computed(() => props.nodes.filter((node) => node.kind !== 'router'))

const sidOptions = computed(() =>
  props.nodes.flatMap((node) =>
    node.sids.map((sid) => ({ sid, owner: node.id })),
  ),
)

watch(
  () => props.initial,
  (value) => {
    if (value) {
      form.id = value.id
      form.name = value.name
      form.src = value.src
      form.dst = value.dst
      form.class_id = value.class_id
      form.encap_node = value.encap_node ?? 'r1'
      form.mode = value.mode
      form.active = value.active
      form.segments = [...value.segment_list]
      return
    }
    form.id = ''
    form.name = ''
    form.src = hosts.value[0]?.id ?? 'h1'
    form.dst = hosts.value[1]?.id ?? 'h2'
    form.class_id = props.classes[0]?.id ?? 'voice'
    form.encap_node = defaultEncap(form.src)
    form.mode = 'encap'
    // Default to a candidate: creating another active policy for the same
    // (encap_node, dst) would be rejected until the primary is withdrawn.
    form.active = false
    const template = props.policies.find((item) => item.active) ?? props.policies[0]
    form.segments = template
      ? [...template.segment_list]
      : sidOptions.value.map((item) => item.sid).slice(0, 2)
  },
  { immediate: true },
)

function defaultEncap(src: string): string {
  const match = props.links.find(
    (item) => item.src === src || item.dst === src,
  )
  if (match) {
    const other = match.src === src ? match.dst : match.src
    if (routers.value.some((node) => node.id === other)) return other
  }
  return routers.value[0]?.id ?? 'r1'
}

watch(
  () => form.src,
  (src, previous) => {
    if (!form.encap_node || form.encap_node === defaultEncap(previous)) {
      form.encap_node = defaultEncap(src)
    }
  },
)

function toggleSegment(sid: string) {
  const index = form.segments.indexOf(sid)
  if (index >= 0) form.segments.splice(index, 1)
  else form.segments.push(sid)
}

function move(index: number, delta: number) {
  const target = index + delta
  if (target < 0 || target >= form.segments.length) return
  const [item] = form.segments.splice(index, 1)
  form.segments.splice(target, 0, item)
}

const localError = computed(() => {
  if (!/^[a-z][a-z0-9_-]{0,31}$/.test(form.id)) {
    return 'id 必须以小写字母开头，只含小写字母/数字/_/-'
  }
  if (!form.name.trim()) return 'name 不能为空'
  if (!form.src || !form.dst) return '必须选择源和目的节点'
  if (form.src === form.dst) return 'src 与 dst 不能相同'
  if (!form.class_id) return '必须绑定一个 QoS class'
  if (!routers.value.some((node) => node.id === form.encap_node)) {
    return 'encap node 必须是路由器'
  }
  if (form.segments.length === 0) return 'segment list 不能为空'
  for (let index = 1; index < form.segments.length; index += 1) {
    if (form.segments[index] === form.segments[index - 1]) {
      return '相邻 SID 不能重复'
    }
  }
  return null
})

function submit() {
  if (localError.value) return
  emit('save', {
    id: form.id,
    name: form.name.trim(),
    src: form.src,
    dst: form.dst,
    class_id: form.class_id,
    segment_list: [...form.segments],
    mode: form.mode,
    active: form.active,
    encap_node: form.encap_node,
  })
}

const classColor = (id: string) =>
  props.classes.find((item) => item.id === id)?.color ?? '#3ecf8e'
</script>

<template>
  <section class="panel form-panel">
    <header class="panel__head">
      <h2>{{ editing ? `Edit policy · ${initial?.id}` : 'New SRv6 policy' }}</h2>
      <span class="muted">
        encap 在 PE 上安装 ip -6 route replace … seg6 mode encap segs …
      </span>
    </header>

    <form class="form-grid" @submit.prevent="submit">
      <label>
        <span>id</span>
        <input v-model="form.id" :disabled="editing" placeholder="voice-backup" />
      </label>
      <label>
        <span>name</span>
        <input v-model="form.name" placeholder="Voice backup (r3 → r4)" />
      </label>
      <label>
        <span>src</span>
        <select v-model="form.src">
          <option v-for="node in nodes" :key="node.id" :value="node.id">
            {{ node.id }} ({{ node.kind }})
          </option>
        </select>
      </label>
      <label>
        <span>dst</span>
        <select v-model="form.dst">
          <option v-for="node in nodes" :key="node.id" :value="node.id">
            {{ node.id }} ({{ node.kind }})
          </option>
        </select>
      </label>
      <label>
        <span>QoS class</span>
        <select v-model="form.class_id">
          <option v-for="item in classes" :key="item.id" :value="item.id">
            {{ item.id }} · {{ item.name }}
          </option>
        </select>
      </label>
      <label>
        <span>encap node</span>
        <select v-model="form.encap_node">
          <option v-for="node in routers" :key="node.id" :value="node.id">
            {{ node.id }}
          </option>
        </select>
      </label>
      <label>
        <span>mode</span>
        <select v-model="form.mode">
          <option value="encap">encap</option>
          <option value="inline">inline</option>
        </select>
      </label>
      <label class="form-check">
        <span>active</span>
        <input v-model="form.active" type="checkbox" />
      </label>

      <div class="form-wide">
        <div class="sid-label">segment list（按顺序点击 SID 添加/移除）</div>
        <div class="sid-picker">
          <button
            v-for="option in sidOptions"
            :key="option.sid"
            type="button"
            class="sid-option"
            :class="{ 'sid-option--on': form.segments.includes(option.sid) }"
            @click="toggleSegment(option.sid)"
          >
            <span class="mono">{{ option.sid }}</span>
            <span class="muted">{{ option.owner }}</span>
          </button>
        </div>

        <ol v-if="form.segments.length" class="sid-list sid-list--editable">
          <li v-for="(sid, index) in form.segments" :key="`${sid}-${index}`">
            <span class="sid-index">{{ index + 1 }}</span>
            <span class="mono">{{ sid }}</span>
            <button type="button" class="icon-btn" title="move up" @click="move(index, -1)">↑</button>
            <button type="button" class="icon-btn" title="move down" @click="move(index, 1)">↓</button>
            <button type="button" class="icon-btn" title="remove" @click="toggleSegment(sid)">×</button>
          </li>
        </ol>
        <div v-else class="empty-inline">至少选择一个 SID</div>
      </div>

      <div class="form-wide form-preview mono muted">
        {{ form.id || 'policy' }} · class
        <span :style="{ color: classColor(form.class_id) }">●</span>
        {{ form.class_id }} · {{ form.src }} → [{{ form.segments.join(' → ') || '…' }}]
        → {{ form.dst }} · {{ form.active ? 'active' : 'inactive' }}
      </div>

      <p v-if="localError" class="form-error">{{ localError }}</p>

      <div class="form-actions">
        <button type="submit" class="btn btn--primary" :disabled="busy || !!localError">
          {{ editing ? 'Save policy' : 'Create policy' }}
        </button>
        <button type="button" class="btn" :disabled="busy" @click="emit('cancel')">
          Cancel
        </button>
      </div>
    </form>
  </section>
</template>
