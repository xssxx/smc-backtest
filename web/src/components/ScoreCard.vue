<script setup>
import { computed } from 'vue'
import Panel from './Panel.vue'

const props = defineProps({ score: Number, grade: String, parts: Array })

// 270° ring
const R = 52, C = 2 * Math.PI * R, SWEEP = 0.75
const dash = computed(() => `${(props.score / 100) * SWEEP * C} ${C}`)
const track = `${SWEEP * C} ${C}`
const whole = computed(() => Math.floor(props.score))
const frac = computed(() => (props.score % 1).toFixed(1).slice(1))
</script>

<template>
  <Panel title="Score" icon="score"
         info="Average of seven 0–100 sub-scores, each scaled so 50 is roughly break-even. A summary for comparing settings, not a probability of profit.">
    <div class="well body">
      <div class="ring">
        <svg viewBox="0 0 140 140" role="img" :aria-label="`Score ${score.toFixed(1)} of 100`">
          <defs>
            <linearGradient id="score-grad" x1="0" x2="1" y1="1" y2="0">
              <stop offset="0" stop-color="var(--accent-strong)" />
              <stop offset="1" stop-color="var(--accent)" />
            </linearGradient>
          </defs>
          <circle cx="70" cy="70" :r="R" class="track" :stroke-dasharray="track" transform="rotate(135 70 70)" />
          <circle cx="70" cy="70" :r="R" class="value" :stroke-dasharray="dash" transform="rotate(135 70 70)" />
        </svg>
        <div class="num">
          <span class="big">{{ whole }}<small>{{ frac }}</small></span>
          <span class="muted of">/100</span>
          <span class="grade" :class="grade.toLowerCase()">{{ grade }}</span>
        </div>
      </div>
      <ul class="parts">
        <li v-for="p in parts" :key="p.key" :title="p.hint">
          <div class="row"><span>{{ p.label }}</span><span><strong>{{ p.value.toFixed(1) }}</strong><span class="muted">/100</span></span></div>
          <div class="bar"><div :style="{ width: `${p.value}%` }" /></div>
        </li>
      </ul>
    </div>
  </Panel>
</template>

<style scoped>
.body { display: grid; grid-template-columns: 150px minmax(0, 1fr); gap: 16px; align-items: center; }
.ring { position: relative; width: 150px; }
.ring svg { width: 150px; height: 150px; display: block; }
circle { fill: none; stroke-width: 10; stroke-linecap: round; }
.track { stroke: var(--grid); }
.value { stroke: url(#score-grad); filter: drop-shadow(0 0 6px var(--accent-soft)); transition: stroke-dasharray 0.6s; }
.num { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; }
.big { font-size: 34px; font-weight: 700; line-height: 1; }
.big small { font-size: 16px; font-weight: 600; }
.of { font-size: 11px; }
.grade { margin-top: 6px; font-size: 11px; padding: 1px 8px; border-radius: 999px; background: var(--accent-soft); color: var(--accent); }
.grade.weak { background: color-mix(in srgb, var(--neg) 16%, transparent); color: var(--bad-text); }
.grade.strong { background: color-mix(in srgb, var(--pos) 16%, transparent); color: var(--good-text); }
.parts { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.row { display: flex; justify-content: space-between; gap: 8px; font-size: 12px; color: var(--ink-2); }
.row strong { color: var(--ink); }
.bar { height: 5px; background: var(--grid); border-radius: 3px; margin-top: 3px; overflow: hidden; }
.bar div { height: 100%; border-radius: 3px; background: linear-gradient(90deg, var(--accent-strong), var(--accent)); }
@media (max-width: 520px) {
  .body { grid-template-columns: minmax(0, 1fr); justify-items: center; }
  .parts { width: 100%; }
}
</style>
