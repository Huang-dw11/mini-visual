<script setup lang="ts">
import { computed, reactive, watch } from 'vue'

import type { QoSClass } from '../types'
import { mbps } from '../utils/format'

const props = defineProps<{
  initial: QoSClass | null
  busy?: boolean
}>()

const emit = defineEmits<{
  (event: 'save', payload: QoSClass): void
  (event: 'cancel'): void
}>()

const form = reactive({
  id: '',
  name: '',
  dscp: '18',
  priority: 1,
  sharePct: 0,
  rate: 2,
  ceil: 10,
  color: '#a78bfa',
})

const editing = computed(() => props.initial !== null)

watch(
  () => props.initial,
  (value) => {
    if (value) {
      form.id = value.id
      form.name = value.name
      form.dscp = value.dscp.join(', ')
      form.priority = value.queue.priority
      form.sharePct = Math.round(value.bandwidth_share * 100)
      form.rate = value.queue.rate_mbps ?? value.queue.ceil_mbps ?? 1
      form.ceil = value.queue.ceil_mbps ?? form.rate
      form.color = value.color
    } else {
      form.id = ''
      form.name = ''
      form.dscp = '18'
      form.priority = 1
      form.sharePct = 0
      form.rate = 2
      form.ceil = 10
      form.color = '#a78bfa'
    }
  },
  { immediate: true },
)

const dscpValues = computed(() =>
  form.dscp
    .split(',')
    .map((item) => Number(item.trim()))
    .filter((item) => Number.isFinite(item) && item >= 0 && item <= 63),
)

const localError = computed(() => {
  if (!/^[a-z][a-z0-9_-]{0,31}$/.test(form.id)) {
    return 'id 必须以小写字母开头，只含小写字母/数字/_/-'
  }
  if (!form.name.trim()) return 'name 不能为空'
  if (dscpValues.value.length === 0) return '至少一个合法 DSCP（0..63）'
  if (form.rate <= 0) return 'rate 必须 > 0'
  if (form.ceil < form.rate) return 'ceil 不能小于 rate'
  if (form.sharePct < 0 || form.sharePct > 100) return 'share 必须在 0..100%'
  return null
})

const previewShare = computed(() => (form.sharePct / 100).toFixed(2))

function submit() {
  if (localError.value) return
  emit('save', {
    id: form.id,
    name: form.name.trim(),
    dscp: [...new Set(dscpValues.value)],
    priority: form.priority,
    bandwidth_share: form.sharePct / 100,
    queue: {
      kind: 'htb',
      rate_mbps: form.rate,
      ceil_mbps: form.ceil,
      burst: null,
      priority: form.priority,
      quantum: null,
    },
    color: form.color,
    tc_classid: props.initial?.tc_classid ?? null,
  })
}
</script>

<template>
  <section class="panel form-panel">
    <header class="panel__head">
      <h2>{{ editing ? `Edit class · ${initial?.id}` : 'New QoS class' }}</h2>
      <span class="muted">HTB leaf · DSCP → tc flower · rate/ceil ≤ 接入链路容量</span>
    </header>

    <form class="form-grid" @submit.prevent="submit">
      <label>
        <span>id</span>
        <input v-model="form.id" :disabled="editing" placeholder="gaming" />
      </label>
      <label>
        <span>name</span>
        <input v-model="form.name" placeholder="Gaming (AF21)" />
      </label>
      <label>
        <span>DSCP（逗号分隔）</span>
        <input v-model="form.dscp" placeholder="18 (AF21) / 46 (EF)" />
      </label>
      <label>
        <span>priority / HTB prio</span>
        <input v-model.number="form.priority" type="number" min="0" max="7" />
      </label>
      <label>
        <span>bandwidth share %</span>
        <input v-model.number="form.sharePct" type="number" min="0" max="100" />
      </label>
      <label>
        <span>rate Mbps</span>
        <input v-model.number="form.rate" type="number" min="0.1" step="0.1" />
      </label>
      <label>
        <span>ceil Mbps</span>
        <input v-model.number="form.ceil" type="number" min="0.1" step="0.1" />
      </label>
      <label>
        <span>color</span>
        <input v-model="form.color" type="color" />
      </label>

      <div class="form-preview mono muted">
        {{ form.id || 'class' }} · DSCP {{ dscpValues.join(',') || '–' }} ·
        rate {{ form.rate }} / ceil {{ form.ceil }} Mbps ·
        share {{ previewShare }} · {{ mbps(form.rate) }}
      </div>

      <p v-if="localError" class="form-error">{{ localError }}</p>

      <div class="form-actions">
        <button type="submit" class="btn btn--primary" :disabled="busy || !!localError">
          {{ editing ? 'Save class' : 'Create class' }}
        </button>
        <button type="button" class="btn" :disabled="busy" @click="emit('cancel')">
          Cancel
        </button>
      </div>
    </form>
  </section>
</template>
