<script setup>
import { computed, ref } from 'vue'
import { num, pct, signed, tone } from '../format'

const props = defineProps({ rows: Array })
const emit = defineEmits(['apply'])

// parameter columns = fields that actually vary across the grid
const PARAMS = computed(() =>
  Object.keys(props.rows[0] ?? {}).filter(
    (k) => !/^(train|test)_/.test(k) && new Set(props.rows.map((r) => r[k])).size > 1,
  ),
)
const COLS = computed(() => [
  ...PARAMS.value.map((k) => ({ key: k, label: k.replace(/_/g, ' '), fmt: (v) => String(v) })),
  { key: 'train_n', label: 'train n', fmt: (v) => v },
  { key: 'train_avg_r', label: 'train avg R', fmt: signed, toned: true },
  { key: 'test_n', label: 'test n', fmt: (v) => v },
  { key: 'test_avg_r', label: 'test avg R', fmt: signed, toned: true },
  { key: 'test_win', label: 'test win', fmt: (v) => pct(v, 0) },
])

const minTrades = ref(15)
const sortKey = ref('train_avg_r')
const hover = ref(null)

const filtered = computed(() => props.rows.filter((r) => r.train_n >= minTrades.value && r.test_n >= 1))
const cmp = (a, b) => (typeof a === 'number' && typeof b === 'number' ? b - a : String(b).localeCompare(String(a)))
const sorted = computed(() => [...filtered.value].sort((a, b) => cmp(a[sortKey.value] ?? -Infinity, b[sortKey.value] ?? -Infinity)))

const stats = computed(() => {
  const rs = filtered.value
  const both = rs.filter((r) => r.train_avg_r > 0 && r.test_avg_r > 0).length
  const trainPos = rs.filter((r) => r.train_avg_r > 0).length
  const xs = rs.map((r) => r.train_avg_r), ys = rs.map((r) => r.test_avg_r)
  const mean = (a) => a.reduce((s, x) => s + x, 0) / a.length
  const mx = mean(xs), my = mean(ys)
  const cov = xs.reduce((s, x, i) => s + (x - mx) * (ys[i] - my), 0)
  const sd = (a, m) => Math.sqrt(a.reduce((s, x) => s + (x - m) ** 2, 0))
  return { n: rs.length, both, trainPos, corr: rs.length > 2 ? cov / (sd(xs, mx) * sd(ys, my)) : null }
})

// scatter geometry
const W = 560, H = 360, PAD = { l: 48, r: 16, t: 16, b: 40 }
const extent = computed(() => {
  const vals = filtered.value.flatMap((r) => [r.train_avg_r, r.test_avg_r])
  const m = Math.max(0.5, ...vals.map(Math.abs)) * 1.1
  return [-m, m]
})
const sx = (v) => PAD.l + ((v - extent.value[0]) / (extent.value[1] - extent.value[0])) * (W - PAD.l - PAD.r)
const sy = (v) => H - PAD.b - ((v - extent.value[0]) / (extent.value[1] - extent.value[0])) * (H - PAD.t - PAD.b)
const ticks = computed(() => {
  const [lo, hi] = extent.value
  const step = hi > 1.5 ? 0.5 : 0.25
  const out = []
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) out.push(+v.toFixed(2))
  return out
})
</script>

<template>
  <div class="sweep">
    <div class="card">
      <h2>Parameter sweep · tuned on 2020–2023, tested on 2024–2026</h2>
      <p class="secondary">
        Each dot is one parameter combination. If tuning worked, dots would cluster top-right (good in both periods).
        Of {{ stats.n }} combos shown, <strong>{{ stats.trainPos }}</strong> made money in 2020–2023, and only
        <strong>{{ stats.both }}</strong> also made money in 2024–2026. Train/test correlation:
        <strong :class="tone(stats.corr)">{{ num(stats.corr) }}</strong>&nbsp;<span class="muted">(near 0 or negative = past results don't predict future ones).</span>
      </p>
      <label class="filter">
        Min train trades <input v-model.number="minTrades" type="number" min="0" step="5" />
      </label>
      <div class="plot">
        <svg :viewBox="`0 0 ${W} ${H}`" role="img" aria-label="Train vs test average R per parameter combination">
          <rect :x="sx(0)" :y="PAD.t" :width="W - PAD.r - sx(0)" :height="sy(0) - PAD.t" class="quad" />
          <g v-for="t in ticks" :key="t">
            <line :x1="PAD.l" :x2="W - PAD.r" :y1="sy(t)" :y2="sy(t)" :class="t === 0 ? 'axis' : 'grid'" />
            <line :y1="PAD.t" :y2="H - PAD.b" :x1="sx(t)" :x2="sx(t)" :class="t === 0 ? 'axis' : 'grid'" />
            <text :x="PAD.l - 6" :y="sy(t) + 4" text-anchor="end">{{ signed(t) }}</text>
            <text :x="sx(t)" :y="H - PAD.b + 16" text-anchor="middle">{{ signed(t) }}</text>
          </g>
          <text :x="(W + PAD.l) / 2" :y="H - 6" text-anchor="middle" class="title">Train avg R (2020–2023)</text>
          <text :x="12" :y="(H - PAD.b) / 2" text-anchor="middle" class="title" :transform="`rotate(-90 12 ${(H - PAD.b) / 2})`">Test avg R (2024–2026)</text>
          <text :x="W - PAD.r - 6" :y="PAD.t + 14" text-anchor="end" class="title">works in both ↗</text>
          <circle v-for="(r, i) in filtered" :key="i" :cx="sx(r.train_avg_r)" :cy="sy(r.test_avg_r)" r="4.5"
                  class="dot" :class="{ on: hover === r }" @mouseenter="hover = r" @mouseleave="hover = null"
                  @click="emit('apply', r)" />
        </svg>
        <div v-if="hover" class="tooltip card">
          <div v-for="k in PARAMS" :key="k"><span class="muted">{{ k }}</span> {{ hover[k] }}</div>
          <div><span class="muted">train</span> {{ hover.train_n }} trades, <span :class="tone(hover.train_avg_r)">{{ signed(hover.train_avg_r) }}R</span></div>
          <div><span class="muted">test</span> {{ hover.test_n }} trades, <span :class="tone(hover.test_avg_r)">{{ signed(hover.test_avg_r) }}R</span></div>
          <div class="muted">click to load these params</div>
        </div>
      </div>
    </div>

    <div class="card">
      <h2>Combos <span class="muted">— click a header to sort, a row to load it into the backtest</span></h2>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th v-for="c in COLS" :key="c.key" :class="{ sorted: sortKey === c.key }" @click="sortKey = c.key">
                {{ c.label }}{{ sortKey === c.key ? ' ↓' : '' }}
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(r, i) in sorted.slice(0, 50)" :key="i" @click="emit('apply', r)">
              <td v-for="c in COLS" :key="c.key" :class="c.toned ? tone(r[c.key]) : ''">{{ c.fmt(r[c.key]) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</template>

<style scoped>
.sweep { display: flex; flex-direction: column; gap: 16px; }
.filter { display: inline-flex; align-items: center; gap: 8px; margin: 4px 0 8px; }
.filter input { width: 80px; }
.plot { position: relative; max-width: 720px; }
svg { width: 100%; height: auto; display: block; }
svg text { fill: var(--muted); font-size: 11px; }
svg text.title { fill: var(--ink-2); font-size: 12px; }
.grid { stroke: var(--grid); }
.axis { stroke: var(--axis); }
.quad { fill: var(--pos); opacity: 0.06; }
.dot { fill: var(--series-1); stroke: var(--surface); stroke-width: 2; cursor: pointer; opacity: 0.85; }
.dot.on { opacity: 1; stroke: var(--ink); }
.tooltip { position: absolute; top: 8px; left: 56px; font-size: 12px; padding: 8px 10px; pointer-events: none; }
th { cursor: pointer; user-select: none; }
th.sorted { color: var(--ink); }
tbody tr { cursor: pointer; }
tbody tr:hover { background: var(--wash); }
</style>
