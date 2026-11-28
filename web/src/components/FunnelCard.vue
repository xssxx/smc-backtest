<script setup>
import { computed } from 'vue'
import Panel from './Panel.vue'

const props = defineProps({ funnel: Object })

const stages = computed(() =>
  Object.entries(props.funnel)
    .filter(([k]) => /^\d/.test(k))
    .map(([k, n]) => ({ label: k.replace(/^\d+\.\s*/, ''), n })),
)
const drops = computed(() =>
  Object.entries(props.funnel)
    .filter(([k]) => k.startsWith('x '))
    .map(([k, n]) => ({ label: k.slice(2), n }))
    .sort((a, b) => b.n - a.n),
)
const max = computed(() => Math.max(1, ...stages.value.map((s) => s.n)))
</script>

<template>
  <Panel title="Setup funnel" icon="funnel" info="How many setups survive each step of the rules, and why the rest were dropped.">
    <div class="stages">
      <div v-for="(s, i) in stages" :key="s.label" class="stage">
        <span class="label">{{ s.label }}</span>
        <div class="track"><div class="bar" :style="{ width: `${(s.n / max) * 100}%` }" /></div>
        <span class="n">{{ s.n.toLocaleString() }}</span>
        <span class="keep muted">{{ i ? `${Math.round((s.n / stages[i - 1].n) * 100)}% kept` : '' }}</span>
      </div>
    </div>
    <p v-if="drops.length" class="drops secondary">
      Dropped:
      <span v-for="d in drops" :key="d.label" class="drop">{{ d.label }} <strong>{{ d.n.toLocaleString() }}</strong></span>
    </p>
  </Panel>
</template>

<style scoped>
.stages { display: flex; flex-direction: column; gap: 6px; }
.stage { display: grid; grid-template-columns: minmax(90px, 1.2fr) minmax(60px, 2fr) 48px 62px; gap: 8px; align-items: center; }
.label { font-size: 13px; }
.track { height: 14px; }
.bar { height: 100%; min-width: 2px; background: var(--series-1); border-radius: 0 4px 4px 0; }
.n { text-align: right; font-weight: 600; }
.keep { font-size: 12px; }
.drops { margin: 12px 0 0; font-size: 12px; display: flex; flex-wrap: wrap; gap: 4px 14px; }
@media (max-width: 560px) {
  .stage { grid-template-columns: minmax(0, 1fr) 56px; }
  .track, .keep { display: none; }
}
</style>
