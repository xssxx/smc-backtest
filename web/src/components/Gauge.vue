<script setup>
import { computed } from 'vue'

// Half-circle split gauge: `share` (0-1) of the arc in `good` colour, the rest in `bad`.
const props = defineProps({ share: Number, label: String, size: { type: Number, default: 92 } })
const R = 40
const arc = (from, to) => {
  const pt = (t) => [50 - R * Math.cos(Math.PI * t), 50 - R * Math.sin(Math.PI * t)]
  const [x1, y1] = pt(from), [x2, y2] = pt(to)
  return `M${x1} ${y1} A${R} ${R} 0 0 1 ${x2} ${y2}`
}
const s = computed(() => Math.min(Math.max(props.share ?? 0, 0), 1))
const gap = 0.02
</script>

<template>
  <svg :width="size" :height="size * 0.62" viewBox="0 0 100 62" class="gauge" role="img" :aria-label="label">
    <path v-if="s > gap" :d="arc(0, s - gap / 2)" class="good" />
    <path v-if="s < 1 - gap" :d="arc(s + gap / 2, 1)" class="bad" />
    <text x="50" y="56" text-anchor="middle">{{ label }}</text>
  </svg>
</template>

<style scoped>
.gauge path { fill: none; stroke-width: 9; stroke-linecap: round; }
.good { stroke: var(--pos); }
.bad { stroke: var(--neg); }
text { fill: var(--ink); font-size: 11px; font-weight: 600; }
</style>
