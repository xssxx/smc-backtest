<script setup>
import { createChart, LineStyle } from 'lightweight-charts'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { getCandles } from '../api'
import { baseOptions, onSchemeChange, themeColors } from '../chartTheme'
import { dateTime, num, signed, toUnix } from '../format'

const props = defineProps({ trade: Object, index: Number, defaultTf: { type: String, default: 'h1' }, zoneLabel: String })
const el = ref(null)
const error = ref('')
const tf = ref(props.defaultTf)
const showDrawings = ref(true)
const activeStep = ref(null) // clicked checklist step
const hoverStep = ref(null)
const tip = ref(null)
const shapesSvg = ref([]) // rendered geometry
const clip = ref({ w: 0, h: 0 })
let chart, candles, bars = [], lines = []

const TF = { h1: { before: 72, after: 24, step: 3600 }, m15: { before: 24, after: 8, step: 900 }, m5: { before: 8, after: 4, step: 300 } }
const TF_LABEL = { h1: '1H', m15: '15M', m5: '5M' }
const ROLE = {
  premium: 'var(--neg)', discount: 'var(--up)', eq: 'var(--warn)', fvg: 'var(--series-1)', bos: 'var(--series-1)',
  pool: 'var(--series-2)', sweep: 'var(--series-2)', swing: 'var(--ink-2)', touch: 'var(--violet)', range: 'var(--violet)',
  entry: 'var(--ink)',
}

const context = computed(() => props.trade?.context)
const checklist = computed(() => context.value?.checklist ?? [])
const focus = computed(() => hoverStep.value ?? activeStep.value)

function applyTheme() {
  const c = themeColors()
  chart.applyOptions(baseOptions(c))
  candles.applyOptions({ upColor: c.up, downColor: c.down, wickUpColor: c.up, wickDownColor: c.down, borderVisible: false })
  return c
}

// time -> x, using bar positions so times between/outside bars still map (incl. M5 times on a 1H chart)
function xOf(t) {
  if (!bars.length) return null
  const step = TF[tf.value].step
  let lo = 0, hi = bars.length - 1
  if (t <= bars[0].time) return chart.timeScale().logicalToCoordinate((t - bars[0].time) / step)
  if (t >= bars[hi].time) return chart.timeScale().logicalToCoordinate(hi + (t - bars[hi].time) / step)
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1
    bars[mid].time <= t ? (lo = mid) : (hi = mid)
  }
  return chart.timeScale().logicalToCoordinate(lo + (t - bars[lo].time) / (bars[hi].time - bars[lo].time))
}

function render() {
  const ctx = context.value
  if (!chart || !ctx || !showDrawings.value || !bars.length) return (shapesSvg.value = [])
  const end = toUnix(props.trade.exit_time) + TF[tf.value].step
  const y = (p) => candles.priceToCoordinate(p)
  clip.value = { w: chart.timeScale().width(), h: el.value.clientHeight - chart.timeScale().height() }
  shapesSvg.value = ctx.shapes.map((s, k) => {
    const color = ROLE[s.role] ?? 'var(--ink-2)'
    if (s.type === 'box') {
      const x1 = xOf(s.t1), x2 = xOf(s.t2 ?? end), y1 = y(s.top), y2 = y(s.bottom)
      return { k, s, color, kind: 'box', x: Math.min(x1, x2), y: Math.min(y1, y2), w: Math.abs(x2 - x1), h: Math.abs(y2 - y1) }
    }
    if (s.type === 'line') {
      return { k, s, color, kind: 'line', x1: xOf(s.t1), x2: xOf(s.t2 ?? end), y: y(s.price) }
    }
    return { k, s, color, kind: 'point', x: xOf(s.t), y: y(s.price) }
  }).filter((g) => [g.x, g.y, g.x1, g.x2].every((v) => v === undefined || Number.isFinite(v)))
}
let raf = 0
const schedule = () => { cancelAnimationFrame(raf); raf = requestAnimationFrame(render) }

function hitTest(px, py) {
  const hits = []
  for (const g of shapesSvg.value) {
    if (g.kind === 'point' && Math.hypot(px - g.x, py - g.y) < 9) hits.push([0, g])
    else if (g.kind === 'line' && Math.abs(py - g.y) < 5 && px >= Math.min(g.x1, g.x2) - 4 && px <= Math.max(g.x1, g.x2) + 4) hits.push([1, g])
    else if (g.kind === 'box' && px >= g.x && px <= g.x + g.w && py >= g.y && py <= g.y + g.h) hits.push([2 + g.w * g.h / 1e6, g])
  }
  hits.sort((a, b) => a[0] - b[0])
  return hits[0]?.[1]
}

async function load() {
  const t = props.trade
  if (!t) return
  error.value = ''
  activeStep.value = null
  const cfg = TF[tf.value]
  const firstShape = Math.min(...(t.context?.shapes ?? []).map((s) => s.t1 ?? s.t))
  const startSec = Math.min(toUnix(t.entry_time) - cfg.before * 3600, firstShape - 6 * cfg.step)
  const start = new Date(startSec * 1000).toISOString()
  const end = new Date(Date.parse(t.exit_time) + cfg.after * 3600e3).toISOString()
  try {
    bars = await getCandles(tf.value, start, end)
    candles.setData(bars)
  } catch (e) {
    error.value = e.message
    return
  }
  const c = applyTheme()
  lines.forEach((l) => candles.removePriceLine(l))
  lines = [
    { price: t.entry, color: c.ink2, title: 'Entry' },
    { price: t.stop, color: c.neg, title: 'Stop' },
    { price: t.target, color: c.pos, title: 'Target' },
  ].map((l) => candles.createPriceLine({ ...l, lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true }))
  const snap = (iso) => Math.floor(toUnix(iso) / cfg.step) * cfg.step
  const long = t.direction === 1
  candles.setMarkers([
    { time: snap(t.entry_time), position: long ? 'belowBar' : 'aboveBar', color: c.ink, shape: long ? 'arrowUp' : 'arrowDown', text: long ? 'Long' : 'Short' },
    { time: snap(t.exit_time), position: long ? 'aboveBar' : 'belowBar', color: t.r > 0 ? c.pos : c.neg, shape: 'circle', text: `Exit ${signed(t.r)}R` },
  ].sort((a, b) => a.time - b.time))
  chart.timeScale().fitContent()
  schedule()
}

let ro
onMounted(() => {
  chart = createChart(el.value, {})
  candles = chart.addCandlestickSeries({ priceLineVisible: false })
  applyTheme()
  chart.timeScale().subscribeVisibleLogicalRangeChange(schedule)
  chart.subscribeCrosshairMove((p) => {
    schedule()
    const g = p.point && hitTest(p.point.x, p.point.y)
    hoverStep.value = g ? g.s.step : null
    tip.value = g ? { x: p.point.x, y: p.point.y, s: g.s, title: checklist.value[g.s.step - 1]?.title } : null
  })
  ro = new ResizeObserver(schedule)
  ro.observe(el.value)
  load()
})
onSchemeChange(load)
watch(() => props.trade, load)
watch(tf, load)
watch(showDrawings, schedule)
watch(() => props.defaultTf, (v) => (tf.value = v))
onBeforeUnmount(() => { ro?.disconnect(); chart.remove() })

const dim = (g) => focus.value != null && g.s.step !== focus.value
</script>

<template>
  <div class="card">
    <div class="head">
      <div class="title">
        <h2>Trade {{ index != null ? `#${index + 1}` : '' }}</h2>
        <div class="seg" role="group" aria-label="Timeframe">
          <button v-for="(label, k) in TF_LABEL" :key="k" type="button" :class="{ primary: tf === k }" @click="tf = k">
            {{ label }}
          </button>
        </div>
        <label v-if="context" class="toggle"><input v-model="showDrawings" type="checkbox" /> Drawings</label>
      </div>
      <span v-if="trade" class="secondary">
        {{ trade.direction === 1 ? 'Long' : 'Short' }} {{ dateTime(trade.entry_time) }} · entry {{ num(trade.entry) }} ·
        stop {{ num(trade.stop) }} · target {{ num(trade.target) }} ·
        <strong :class="trade.r > 0 ? 'pos' : 'neg'">{{ signed(trade.r) }}R</strong>
      </span>
    </div>
    <p v-if="error" class="neg">{{ error }}</p>

    <div class="body" :class="{ withList: context }">
      <div class="chart-wrap">
        <div ref="el" class="chart" />
        <svg class="overlay" :width="clip.w" :height="clip.h" aria-hidden="true">
          <g v-for="g in shapesSvg" :key="g.k" :class="['shape', g.kind, { dim: dim(g), hot: focus === g.s.step }]" :style="{ '--c': g.color }">
            <template v-if="g.kind === 'box'">
              <rect :x="g.x" :y="g.y" :width="g.w" :height="g.h" />
              <text :x="g.x + 4" :y="g.y + 12">{{ g.s.label }}</text>
            </template>
            <template v-else-if="g.kind === 'line'">
              <line :x1="g.x1" :x2="g.x2" :y1="g.y" :y2="g.y" :stroke-dasharray="g.s.dashed ? '5 4' : null" />
              <text :x="Math.max(g.x1, g.x2) + 4" :y="g.y - 4">{{ g.s.label }}</text>
            </template>
            <template v-else>
              <circle :cx="g.x" :cy="g.y" r="5" />
              <text :x="g.x + 7" :y="g.y - 7">{{ g.s.label }}</text>
            </template>
          </g>
        </svg>
        <div v-if="tip" class="tip card" :style="{ left: `${Math.min(tip.x + 14, clip.w - 230)}px`, top: `${tip.y + 14}px` }">
          <div class="muted small">Step {{ tip.s.step }} · {{ tip.title }}</div>
          <strong>{{ tip.s.label }}</strong>
          <div v-if="tip.s.note" class="small">{{ tip.s.note }}</div>
        </div>
      </div>

      <ol v-if="context" class="checklist">
        <li class="muted small hint">Why this trade? Hover a drawing or click a step.</li>
        <li v-for="c in checklist" :key="c.step" :class="{ on: focus === c.step }"
            @click="activeStep = activeStep === c.step ? null : c.step"
            @mouseenter="hoverStep = c.step" @mouseleave="hoverStep = null">
          <span class="num">{{ c.step }}</span>
          <div>
            <div class="ctitle">✓ {{ c.title }}</div>
            <div class="small secondary">{{ c.detail }}</div>
          </div>
        </li>
      </ol>
    </div>
  </div>
</template>

<style scoped>
.head { display: flex; flex-wrap: wrap; gap: 4px 12px; justify-content: space-between; align-items: center; margin-bottom: 8px; }
.title { display: flex; gap: 10px; align-items: center; }
.seg { display: flex; }
.seg button { padding: 2px 10px; font-size: 12px; }
.seg button:first-child { border-radius: 6px 0 0 6px; }
.seg button:last-child { border-radius: 0 6px 6px 0; }
.seg button + button { border-left: none; }
.seg button:not(:first-child):not(:last-child) { border-radius: 0; }
.toggle { display: inline-flex; align-items: center; gap: 4px; font-size: 12px; color: var(--ink-2); }
.toggle input { width: auto; }
.body { display: grid; grid-template-columns: minmax(0, 1fr); gap: 14px; }
.body.withList { grid-template-columns: minmax(0, 1fr) 300px; }
.chart-wrap { position: relative; }
.chart { height: 460px; }
.overlay { position: absolute; left: 0; top: 0; z-index: 3; pointer-events: none; overflow: hidden; }
.shape { transition: opacity 0.15s; }
.shape.dim { opacity: 0.18; }
.shape rect { fill: var(--c); fill-opacity: 0.12; stroke: var(--c); stroke-opacity: 0.7; stroke-width: 1; }
.shape.hot rect { fill-opacity: 0.22; stroke-width: 2; }
.shape line { stroke: var(--c); stroke-width: 1.5; }
.shape.hot line { stroke-width: 2.5; }
.shape circle { fill: var(--surface); stroke: var(--c); stroke-width: 2; }
.shape text { fill: var(--c); font-size: 11px; font-weight: 600; paint-order: stroke; stroke: var(--surface); stroke-width: 3px; }
.tip { position: absolute; z-index: 4; width: 220px; padding: 8px 10px; font-size: 12px; pointer-events: none; display: flex; flex-direction: column; gap: 2px; }
.small { font-size: 11px; line-height: 1.4; }
.checklist { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 4px; max-height: 460px; overflow-y: auto; }
.checklist li { display: flex; gap: 8px; padding: 6px 8px; border-radius: 6px; cursor: pointer; border: 1px solid transparent; }
.checklist li.hint { cursor: default; padding-top: 0; }
.checklist li:not(.hint):hover, .checklist li.on { background: var(--wash); border-color: var(--border); }
.num {
  flex: none; width: 20px; height: 20px; border-radius: 50%; background: var(--series-1); color: #fff;
  font-size: 11px; font-weight: 600; display: grid; place-items: center;
}
.ctitle { font-weight: 600; font-size: 13px; }
@media (max-width: 1100px) {
  .body.withList { grid-template-columns: minmax(0, 1fr); }
  .checklist { max-height: none; }
}
</style>
