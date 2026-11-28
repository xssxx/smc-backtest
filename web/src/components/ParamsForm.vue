<script setup>
import { computed, reactive, watch } from 'vue'

const props = defineProps({ defaults: Object, help: Object, options: Object, params: Object, loading: Boolean })
const emit = defineEmits(['run'])

const label = (key) => key.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase()).replace(/\bltf\b/i, '5M').replace(/\b(atr|fvg|poi|mss|rr)\b/gi, (m) => m.toUpperCase())
const step = (v) => (Number.isInteger(v) ? 1 : v < 0.01 ? 0.0005 : 0.05)

const fields = computed(() =>
  Object.entries(props.defaults).map(([key, v]) => ({
      key,
      label: label(key),
      help: props.help[key] ?? '',
      kind: typeof v === 'boolean' ? 'bool' : props.options?.[key] ? 'select' : 'number',
      choices: props.options?.[key] ?? [],
      step: typeof v === 'number' ? step(v) : null,
    })),
)

const form = reactive({})
watch(() => props.params, (p) => p && Object.assign(form, p), { immediate: true })

const reset = () => Object.assign(form, props.defaults)
const submit = () => emit('run', { ...form })
</script>

<template>
  <form class="card params" @submit.prevent="submit">
    <h2>Parameters</h2>
    <label v-for="f in fields" :key="f.key" :class="{ inline: f.kind === 'bool' }">
      <span>{{ f.label }}</span>
      <input v-if="f.kind === 'number'" v-model.number="form[f.key]" type="number" :step="f.step" min="0" required />
      <select v-else-if="f.kind === 'select'" v-model="form[f.key]">
        <option v-for="c in f.choices" :key="c" :value="c">{{ c.replace(/_/g, ' + ') }}</option>
      </select>
      <input v-else v-model="form[f.key]" type="checkbox" />
      <small class="muted">{{ f.help }}</small>
    </label>
    <div class="actions">
      <button type="submit" class="primary" :disabled="loading">{{ loading ? 'Running…' : 'Run backtest' }}</button>
      <button type="button" @click="reset">Reset</button>
    </div>
  </form>
</template>

<style scoped>
.params { display: flex; flex-direction: column; gap: 12px; }
label { display: flex; flex-direction: column; gap: 3px; }
label span { font-weight: 500; }
label.inline { display: grid; grid-template-columns: 1fr auto; align-items: center; }
label.inline small { grid-column: 1 / -1; }
label.inline input { width: 16px; height: 16px; }
select {
  font: inherit; padding: 5px 8px; border: 1px solid var(--border); border-radius: 6px;
  background: var(--page); color: var(--ink);
}
small { font-size: 11px; line-height: 1.3; }
.actions { display: flex; gap: 8px; position: sticky; bottom: 0; background: var(--surface); padding-top: 4px; }
</style>
