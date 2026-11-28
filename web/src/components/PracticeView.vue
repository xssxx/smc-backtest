<script setup>
import { createChart, LineStyle } from 'lightweight-charts'
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { getCandles } from '../api'
import { baseOptions, onSchemeChange, themeColors } from '../chartTheme'
import { dateTime, num, signed, toUnix } from '../format'

const props = defineProps({ trades: Array, defaultTf: String, rr: { type: Number, default: 2 } })
const SPREAD = 0.3
const TF = { h1: { step: 3600, before: 120, after: 72 }, m15: { step: 900, before: 160, after: 192 }, m5: { step: 300, before: 200, after: 288 } }
const TF_LABEL = { h1: '1H', m15: '15M', m5: '5M' }
const LINES = [
  { k: 'hi', label: 'Swing high', color: 'var(--ink-2)', side: 'left' },
  { k: 'lo', label: 'Swing low', color: 'var(--ink-2)', side: 'left' },
  { k: 'entry', label: 'Entry', color: 'var(--accent)', side: 'right', off: 6 },
  { k: 'sl', label: 'SL', color: 'var(--neg)', side: 'right', off: 130 },
  { k: 'tp', label: 'TP', color: 'var(--pos)', side: 'right', off: 254 },
]
const ROLE = {
  premium: 'var(--neg)', discount: 'var(--up)', eq: 'var(--warn)', fvg: 'var(--series-1)', bos: 'var(--series-1)',
  pool: 'var(--series-2)', sweep: 'var(--series-2)', swing: 'var(--ink-2)', touch: 'var(--violet)', range: 'var(--violet)',
  entry: 'var(--ink)',
}

const el = ref(null)
const tf = ref(TF[props.defaultTf] ? props.defaultTf : 'm15')
const idx = ref(randomIdx())
const lv = reactive({ hi: 0, lo: 0, entry: 0, sl: 0, tp: 0 })
const set = reactive({ zone: 50, rr: props.rr, tpMode: 'rr', buffer: 5 })
const revealed = ref(false)
const outcome = ref(null)
const error = ref('')
const busy = ref(false)
const geo = ref({})
const plot = ref({ w: 0, h: 0 })
const tally = reactive({ n: 0, you: 0, sys: 0 })
const showWhy = ref(true)
const pinStep = ref(null)
const hoverStep = ref(null)
const shapes = ref([])
let chart, series, past = [], future = [], shown = [], sysLines = [], drag = null

const trade = computed(() => props.trades[idx.value])
const checklist = computed(() => trade.value?.context?.checklist ?? [])
const focus = computed(() => hoverStep.value ?? pinStep.value)
const d = computed(() => trade.value?.direction ?? 1)
const range = computed(() => lv.hi - lv.lo)
const zonePrice = computed(() => (d.value === 1 ? lv.hi - (set.zone / 100) * range.value : lv.lo + (set.zone / 100) * range.value))
const retrace = computed(() => (range.value > 0 ? (d.value === 1 ? lv.hi - lv.entry : lv.entry - lv.lo) / range.value : 0))
const risk = computed(() => (lv.entry - lv.sl) * d.value)
const reward = computed(() => (lv.tp - lv.entry) * d.value)
const checks = computed(() => [
  { ok: range.value > 0, text: 'Swing high อยู่เหนือ swing low' },
  { ok: retrace.value * 100 >= set.zone, text: `Entry ย่อลึก ${(retrace.value * 100).toFixed(1)}% ≥ ${set.zone}% (${d.value === 1 ? 'discount' : 'premium'})` },
  { ok: risk.value > 0, text: `SL อยู่${d.value === 1 ? 'ใต้' : 'เหนือ'} entry` },
  { ok: (d.value === 1 ? lv.sl <= lv.lo : lv.sl >= lv.hi), text: `SL เลย swing ${d.value === 1 ? 'low' : 'high'}`, soft: true },
  { ok: reward.value > 0 && risk.value > 0 && reward.value / risk.value >= set.rr - 1e-9, text: `RR ${risk.value > 0 ? (reward.value / risk.value).toFixed(2) : '—'} ≥ ${set.rr}` },
])
const canReveal = computed(() => !revealed.value && risk.value > 0 && reward.value > 0)

function randomIdx() {
  return Math.floor(Math.random() * props.trades.length)
}

function syncTp() {
  if (set.tpMode === 'rr') lv.tp = +(lv.entry + d.value * set.rr * Math.abs(lv.entry - lv.sl)).toFixed(2)
  else if (set.tpMode === 'swing') lv.tp = d.value === 1 ? lv.hi : lv.lo
}
watch(() => [lv.entry, lv.sl, lv.hi, lv.lo, set.rr, set.tpMode], syncTp)

function slAtSwing() {
  const pad = (set.buffer / 100) * range.value
  lv.sl = +(d.value === 1 ? lv.lo - pad : lv.hi + pad).toFixed(2)
}

// Start from the range the system itself drew for this trade (premium/discount, range box or swing points).
function systemLevels(t) {
  const ps = []
  for (const s of t.context?.shapes ?? []) {
    if (s.type === 'box' && ['premium', 'discount', 'range'].includes(s.role)) ps.push(s.top, s.bottom)
    if (s.type === 'point' && s.role === 'swing') ps.push(s.price)
  }
  return ps
}

function resetLines() {
  const t = trade.value
  let ps = systemLevels(t)
  if (ps.length < 2) ps = past.slice(-60).flatMap((b) => [b.high, b.low])
  Object.assign(lv, { hi: Math.max(...ps), lo: Math.min(...ps), entry: t.entry, sl: t.stop, tp: t.target })
  set.tpMode = 'manual'
}

function applyTheme() {
  const c = themeColors()
  chart.applyOptions(baseOptions(c))
  series.applyOptions({ upColor: c.up, downColor: c.down, wickUpColor: c.up, wickDownColor: c.down, borderVisible: false })
  return c
}

async function load() {
  const t = trade.value
  if (!t || !chart) return
  busy.value = true
  error.value = ''
  revealed.value = false
  outcome.value = null
  const cfg = TF[tf.value]
  const entryT = toUnix(t.entry_time)
  const shapeT = Math.min(entryT, ...(t.context?.shapes ?? []).map((s) => s.t1 ?? s.t))
  const start = Math.min(entryT - cfg.before * cfg.step, shapeT - 10 * cfg.step)
  const iso = (s) => new Date(s * 1000).toISOString()
  try {
    // reveal window covers at least the system's own exit
    const end = Math.max(entryT + cfg.after * cfg.step, toUnix(t.exit_time) + 12 * cfg.step)
    const bars = await getCandles(tf.value, iso(start), iso(end), 8000)
    const cut = Math.floor(entryT / cfg.step) * cfg.step // the fill bar and everything after stay hidden
    past = bars.filter((b) => b.time < cut)
    future = bars.filter((b) => b.time >= cut)
  } catch (e) {
    error.value = e.message
    return
  } finally {
    busy.value = false
  }
  sysLines.forEach((l) => series.removePriceLine(l))
  sysLines = []
  series.setMarkers([])
  shown = past
  pinStep.value = null
  series.setData(past)
  resetLines()
  const ext = [lv.hi, lv.lo, lv.sl, lv.tp, t.stop, t.target]
  series.applyOptions({
    autoscaleInfoProvider: (orig) => {
      const r = orig()
      if (r) Object.assign(r.priceRange, { minValue: Math.min(r.priceRange.minValue, ...ext), maxValue: Math.max(r.priceRange.maxValue, ...ext) })
      return r
    },
  })
  const firstShape = past.findIndex((b) => b.time >= shapeT)
  chart.timeScale().setVisibleLogicalRange({ from: Math.max(past.length - 600, Math.min(past.length - 150, firstShape - 8)), to: past.length + 25 })
  schedule()
}

function simulate() {
  const dd = d.value
  let fill = null, fillT
  const done = (reason, price, time) => ({ reason, fill, fillT, exit: price, exitT: time, r: ((price - fill) * dd - SPREAD) / Math.abs(fill - lv.sl) })
  for (const b of future) {
    if (fill == null) {
      if (!((dd === 1) ? b.low <= lv.entry : b.high >= lv.entry)) continue
      fill = dd === 1 ? Math.min(b.open, lv.entry) : Math.max(b.open, lv.entry)
      fillT = b.time
      if ((dd === 1) ? b.low <= lv.sl : b.high >= lv.sl) return done('stop', lv.sl, b.time)
      continue
    }
    if ((dd === 1) ? b.low <= lv.sl : b.high >= lv.sl) return done('stop', lv.sl, b.time)
    if ((dd === 1) ? b.high >= lv.tp : b.low <= lv.tp) return done('target', lv.tp, b.time)
  }
  if (fill == null) return { reason: 'nofill' }
  const last = future[future.length - 1]
  return done('open', last.close, last.time)
}

function reveal() {
  if (!canReveal.value) return
  const c = themeColors()
  const t = trade.value
  shown = [...past, ...future]
  series.setData(shown)
  outcome.value = simulate()
  revealed.value = true
  const o = outcome.value
  const marks = []
  if (o.fill != null) {
    marks.push({ time: o.fillT, position: d.value === 1 ? 'belowBar' : 'aboveBar', color: c.accent, shape: d.value === 1 ? 'arrowUp' : 'arrowDown', text: 'คุณเข้า' })
    marks.push({ time: o.exitT, position: d.value === 1 ? 'aboveBar' : 'belowBar', color: o.r > 0 ? c.pos : c.neg, shape: 'circle', text: `${signed(o.r)}R` })
  }
  series.setMarkers(marks.sort((a, b) => a.time - b.time))
  sysLines = [
    { price: t.entry, title: 'ระบบ entry' }, { price: t.stop, title: 'ระบบ SL' }, { price: t.target, title: 'ระบบ TP' },
  ].map((l) => series.createPriceLine({ ...l, color: c.muted, lineWidth: 1, lineStyle: LineStyle.Dotted, axisLabelVisible: false }))
  tally.n += 1
  tally.you += o.r ?? 0
  tally.sys += t.r
  chart.timeScale().setVisibleLogicalRange({ ...chart.timeScale().getVisibleLogicalRange(), to: past.length + future.length })
  schedule()
}

function next() {
  let k = randomIdx()
  if (props.trades.length > 1) while (k === idx.value) k = randomIdx()
  idx.value = k
}

// time -> x via bar positions, so times between or outside bars still map
function xOf(t) {
  if (!shown.length) return null
  const step = TF[tf.value].step
  const last = shown.length - 1
  if (t <= shown[0].time) return chart.timeScale().logicalToCoordinate((t - shown[0].time) / step)
  if (t >= shown[last].time) return chart.timeScale().logicalToCoordinate(last + (t - shown[last].time) / step)
  let lo = 0, hi = last
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1
    shown[mid].time <= t ? (lo = mid) : (hi = mid)
  }
  return chart.timeScale().logicalToCoordinate(lo + (t - shown[lo].time) / (shown[hi].time - shown[lo].time))
}

function render() {
  if (!series || !el.value) return
  const y = (p) => series.priceToCoordinate(p)
  plot.value = { w: chart.timeScale().width(), h: el.value.clientHeight - chart.timeScale().height() }
  geo.value = { ...Object.fromEntries(LINES.map((l) => [l.k, y(lv[l.k])])), zone: y(zonePrice.value), eq: y((lv.hi + lv.lo) / 2) }
  const ctx = trade.value?.context
  if (!showWhy.value || !ctx || !shown.length) return (shapes.value = [])
  // open-ended drawings stop at the hidden part until the answer is revealed
  const end = revealed.value ? toUnix(trade.value.exit_time) : shown[shown.length - 1].time + TF[tf.value].step
  shapes.value = ctx.shapes.map((s, k) => {
    const color = ROLE[s.role] ?? 'var(--ink-2)'
    if (s.type === 'box') {
      const x1 = xOf(s.t1), x2 = xOf(s.t2 ?? end), y1 = y(s.top), y2 = y(s.bottom)
      return { k, s, color, kind: 'box', x: Math.min(x1, x2), y: Math.min(y1, y2), w: Math.abs(x2 - x1), h: Math.abs(y2 - y1) }
    }
    if (s.type === 'line') return { k, s, color, kind: 'line', x1: xOf(s.t1), x2: xOf(s.t2 ?? end), y: y(s.price) }
    return { k, s, color, kind: 'point', x: xOf(s.t), y: y(s.price) }
  }).filter((g) => [g.x, g.y, g.x1, g.x2].every((v) => v === undefined || Number.isFinite(v)))
}
const dim = (g) => focus.value != null && g.s.step !== focus.value
let raf = 0
const schedule = () => { cancelAnimationFrame(raf); raf = requestAnimationFrame(render) }
watch([lv, set, showWhy], schedule)

function down(k, e) {
  if (revealed.value) return
  drag = k
  e.currentTarget.setPointerCapture(e.pointerId)
  chart.applyOptions({ handleScroll: false, handleScale: false })
}
function move(e) {
  if (!drag) return
  const p = series.coordinateToPrice(e.clientY - el.value.getBoundingClientRect().top)
  if (p == null) return
  lv[drag] = +p.toFixed(2)
  if (drag === 'tp') set.tpMode = 'manual'
}
function up() {
  drag = null
  chart.applyOptions({ handleScroll: true, handleScale: true })
}

const zoneBox = computed(() => {
  const g = geo.value
  const ext = d.value === 1 ? g.lo : g.hi
  if (![g.zone, ext].every(Number.isFinite)) return null
  return { top: Math.min(g.zone, ext), height: Math.abs(ext - g.zone) }
})

let ro
onMounted(() => {
  chart = createChart(el.value, {})
  series = chart.addCandlestickSeries({ priceLineVisible: false })
  applyTheme()
  chart.timeScale().subscribeVisibleLogicalRangeChange(schedule)
  chart.subscribeCrosshairMove(schedule)
  ro = new ResizeObserver(schedule)
  ro.observe(el.value)
  load()
})
onSchemeChange(() => { applyTheme(); schedule() })
watch([idx, tf], load)
watch(() => props.trades, () => { idx.value = randomIdx(); load() })
onBeforeUnmount(() => { ro?.disconnect(); chart.remove() })
</script>

<template>
  <div class="card">
    <div class="head">
      <div class="title">
        <h2>ฝึกอ่านกราฟ</h2>
        <label class="toggle"><input v-model="showWhy" type="checkbox" /> เหตุผลของระบบ</label>
        <div class="seg" role="group" aria-label="Timeframe">
          <button v-for="(label, k) in TF_LABEL" :key="k" type="button" :class="{ primary: tf === k }" @click="tf = k">{{ label }}</button>
        </div>
      </div>
      <span v-if="trade" class="secondary">
        ตัวอย่าง {{ idx + 1 }}/{{ trades.length }} · {{ dateTime(trade.entry_time) }} ·
        <strong :class="d === 1 ? 'pos' : 'neg'">{{ d === 1 ? 'Long' : 'Short' }}</strong> setup
      </span>
    </div>
    <p class="muted small intro">
      กราฟหยุดก่อนแท่งที่ระบบเข้าเทรด ลากเส้น swing high/low, entry, SL, TP ได้เอง แล้วตั้ง % ทางขวาให้ถูกใจ จากนั้นกด <b>เฉลย</b> เพื่อดูแท่งถัดไป
    </p>
    <p v-if="error" class="neg">{{ error }}</p>

    <div class="body">
      <div class="chart-wrap" :class="{ busy }">
        <div ref="el" class="chart" />
        <div class="overlay" :style="{ width: `${plot.w}px`, height: `${plot.h}px` }">
          <svg class="why" :width="plot.w" :height="plot.h" aria-hidden="true">
            <g v-for="g in shapes" :key="g.k" :class="['shape', g.kind, { dim: dim(g), hot: focus === g.s.step }]" :style="{ '--c': g.color }">
              <template v-if="g.kind === 'box'">
                <rect :x="g.x" :y="g.y" :width="g.w" :height="g.h" />
                <text :x="g.x + 4" :y="g.y + 12">{{ g.s.label }}</text>
              </template>
              <template v-else-if="g.kind === 'line'">
                <line :x1="g.x1" :x2="g.x2" :y1="g.y" :y2="g.y" :stroke-dasharray="g.s.dashed ? '5 4' : null" />
                <text :x="Math.min(g.x1, g.x2) + 4" :y="g.y - 4">{{ g.s.label }}{{ focus === g.s.step && g.s.note ? ` · ${g.s.note}` : '' }}</text>
              </template>
              <template v-else>
                <circle :cx="g.x" :cy="g.y" r="5" />
                <text :x="g.x + 7" :y="g.y - 7">{{ g.s.label }}{{ focus === g.s.step && g.s.note ? ` · ${g.s.note}` : '' }}</text>
              </template>
            </g>
          </svg>
          <div v-if="zoneBox" class="zone" :class="d === 1 ? 'disc' : 'prem'" :style="{ top: `${zoneBox.top}px`, height: `${zoneBox.height}px` }">
            <span>{{ d === 1 ? 'Discount' : 'Premium' }} ≥ {{ set.zone }}%</span>
          </div>
          <div v-if="Number.isFinite(geo.eq)" class="guide" :style="{ top: `${geo.eq}px` }"><span>50%</span></div>
          <div v-if="Number.isFinite(geo.zone) && set.zone !== 50" class="guide mine" :style="{ top: `${geo.zone}px` }"><span>{{ set.zone }}%</span></div>
          <div v-for="l in LINES" v-show="Number.isFinite(geo[l.k])" :key="l.k" class="hline" :class="[l.side, { locked: revealed }]"
               :style="{ top: `${geo[l.k]}px`, '--c': l.color }"
               @pointerdown="down(l.k, $event)" @pointermove="move" @pointerup="up" @pointercancel="up">
            <i /><span :style="l.off != null ? { right: `${l.off}px` } : null">{{ l.label }} {{ num(lv[l.k]) }}</span>
          </div>
        </div>
      </div>

      <aside class="side">
        <section>
          <h3>กฎของคุณ</h3>
          <label>ต้องย่อลึกอย่างน้อย (% ของ range)
            <input v-model.number="set.zone" type="number" min="0" max="100" step="0.1" />
          </label>
          <div class="presets">
            <button v-for="z in [50, 61.8, 70.5, 78.6]" :key="z" type="button" :class="{ primary: set.zone === z }" @click="set.zone = z">{{ z }}%</button>
          </div>
          <label>TP
            <select v-model="set.tpMode">
              <option value="rr">RR คงที่</option>
              <option value="swing">ที่ swing ฝั่งตรงข้าม</option>
              <option value="manual">ลากเอง</option>
            </select>
          </label>
          <label>RR ขั้นต่ำ <input v-model.number="set.rr" type="number" min="0.5" step="0.5" /></label>
          <div class="row">
            <label>SL buffer (% ของ range) <input v-model.number="set.buffer" type="number" min="0" step="1" /></label>
            <button type="button" :disabled="revealed" @click="slAtSwing">วาง SL ที่ swing</button>
          </div>
        </section>

        <section>
          <h3>ตัวเลขตอนนี้</h3>
          <dl>
            <dt>Range</dt><dd>${{ num(range) }}</dd>
            <dt>Entry ย่อ</dt><dd>{{ (retrace * 100).toFixed(1) }}%</dd>
            <dt>Risk</dt><dd>${{ num(risk) }}</dd>
            <dt>Reward</dt><dd>${{ num(reward) }}</dd>
          </dl>
          <ul class="checks">
            <li v-for="c in checks" :key="c.text" :class="c.ok ? 'pos' : c.soft ? 'warn' : 'neg'">{{ c.ok ? '✓' : c.soft ? '!' : '✗' }} {{ c.text }}</li>
          </ul>
        </section>

        <div class="actions">
          <button class="primary" type="button" :disabled="!canReveal" @click="reveal">เฉลย</button>
          <button type="button" @click="next">ตัวอย่างถัดไป</button>
          <button type="button" :disabled="revealed" @click="resetLines">ใช้เส้นของระบบ</button>
        </div>

        <section v-if="outcome" class="result">
          <h3>ผลเฉลย</h3>
          <p v-if="outcome.reason === 'nofill'" class="warn">ราคาไม่กลับมาถึง entry ของคุณ (ไม่ได้เข้าเทรด)</p>
          <p v-else>
            คุณ: <strong :class="outcome.r > 0 ? 'pos' : 'neg'">{{ signed(outcome.r) }}R</strong>
            ({{ { stop: 'โดน SL', target: 'ถึง TP', open: 'ยังไม่จบในช่วงที่แสดง' }[outcome.reason] }})
          </p>
          <p>ระบบ: <strong :class="trade.r > 0 ? 'pos' : 'neg'">{{ signed(trade.r) }}R</strong> ({{ trade.reason }}) — เส้นจุดสีเทาบนกราฟ</p>
          <p class="muted small">รวม {{ tally.n }} ตัวอย่าง · คุณ {{ signed(tally.you) }}R · ระบบ {{ signed(tally.sys) }}R · หัก spread ${{ SPREAD }}</p>
        </section>
      </aside>
    </div>

    <section v-if="showWhy && checklist.length" class="why-list">
      <h3>ทำไมระบบถึงเข้าเทรดนี้ — ตรวจทีละข้อว่าตรงกับกราฟไหม</h3>
      <p class="muted small">ชี้หรือคลิกแต่ละข้อเพื่อไฮไลต์สิ่งที่ระบบวาดบนกราฟ ตัวเลขทุกตัวมาจากแท่งเทียนจริงตอนที่ระบบตัดสินใจ</p>
      <ol>
        <li v-for="c in checklist" :key="c.step" :class="{ on: focus === c.step }"
            @click="pinStep = pinStep === c.step ? null : c.step" @mouseenter="hoverStep = c.step" @mouseleave="hoverStep = null">
          <span class="n">{{ c.step }}</span>
          <div><div class="ct">{{ c.title }}</div><div class="small secondary">{{ c.detail }}</div></div>
        </li>
      </ol>
    </section>
  </div>
</template>

<style scoped>
.head { display: flex; flex-wrap: wrap; gap: 4px 12px; justify-content: space-between; align-items: center; }
.title { display: flex; gap: 10px; align-items: center; }
.seg { display: flex; }
.seg button { padding: 2px 10px; font-size: 12px; border-radius: 0; }
.seg button:first-child { border-radius: 6px 0 0 6px; }
.seg button:last-child { border-radius: 0 6px 6px 0; }
.seg button + button { border-left: none; }
.intro { margin: 6px 0 10px; }
.small { font-size: 12px; }
.body { display: grid; grid-template-columns: minmax(0, 1fr) 300px; gap: 16px; }
.chart-wrap { position: relative; }
.chart-wrap.busy { opacity: 0.5; }
.chart { height: 520px; }
.overlay { position: absolute; left: 0; top: 0; z-index: 3; pointer-events: none; overflow: hidden; }
.zone { position: absolute; left: 0; right: 0; }
.zone.disc span { bottom: 4px; }
.zone.prem span { top: 4px; }
.zone.disc { background: color-mix(in srgb, var(--pos) 10%, transparent); }
.zone.prem { background: color-mix(in srgb, var(--neg) 10%, transparent); }
.zone span { position: absolute; left: 50%; transform: translateX(-50%); font-size: 11px; color: var(--muted); }
.guide { position: absolute; left: 0; right: 0; border-top: 1px dashed var(--muted); }
.guide.mine { border-top-color: var(--warn); }
.guide span { position: absolute; left: 50%; top: -16px; font-size: 11px; color: var(--muted); }
.guide.mine span { color: var(--warn); }
.hline { position: absolute; left: 0; right: 0; height: 14px; margin-top: -7px; pointer-events: auto; cursor: ns-resize; touch-action: none; }
.hline.locked { cursor: default; }
.hline i { position: absolute; left: 0; right: 0; top: 6px; border-top: 2px solid var(--c); }
.hline span {
  position: absolute; top: -4px; font-size: 11px; font-weight: 600; padding: 1px 6px; border-radius: 4px; white-space: nowrap;
  background: var(--c); color: var(--surface);
}
.hline.left span { left: 6px; }
.hline.right span { right: 6px; }
.hline:hover i { border-top-width: 3px; }
.why { position: absolute; left: 0; top: 0; overflow: hidden; }
.shape { transition: opacity 0.15s; }
.shape.dim { opacity: 0.15; }
.shape rect { fill: var(--c); fill-opacity: 0.1; stroke: var(--c); stroke-opacity: 0.7; stroke-width: 1; }
.shape.hot rect { fill-opacity: 0.22; stroke-width: 2; }
.shape line { stroke: var(--c); stroke-width: 1.5; }
.shape.hot line { stroke-width: 2.5; }
.shape circle { fill: var(--surface); stroke: var(--c); stroke-width: 2; }
.shape text { fill: var(--c); font-size: 11px; font-weight: 600; paint-order: stroke; stroke: var(--surface); stroke-width: 3px; }
.toggle { display: inline-flex; align-items: center; gap: 4px; font-size: 12px; color: var(--ink-2); }
.toggle input { width: auto; }
.why-list { margin-top: 16px; border-top: 1px solid var(--border); padding-top: 12px; }
.why-list h3 { font-size: 14px; margin: 0 0 2px; }
.why-list ol { list-style: none; margin: 8px 0 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 380px), 1fr)); gap: 6px; }
.why-list li { display: flex; gap: 10px; padding: 8px 10px; border-radius: 8px; border: 1px solid var(--border); cursor: pointer; }
.why-list li.on, .why-list li:hover { background: var(--wash); border-color: var(--accent); }
.why-list .n {
  flex: none; width: 22px; height: 22px; border-radius: 50%; background: var(--series-1); color: #fff;
  font-size: 11px; font-weight: 600; display: grid; place-items: center;
}
.why-list .ct { font-weight: 600; font-size: 13px; margin-bottom: 2px; }
.side { display: flex; flex-direction: column; gap: 14px; font-size: 13px; }
.side h3 { font-size: 13px; margin: 0 0 6px; }
.side label { display: flex; flex-direction: column; gap: 3px; margin-bottom: 8px; color: var(--ink-2); font-size: 12px; }
.presets { display: flex; gap: 4px; margin: -2px 0 10px; flex-wrap: wrap; }
.presets button { padding: 2px 8px; font-size: 12px; }
.row { display: flex; gap: 8px; align-items: flex-end; }
.row label { flex: 1; margin: 0; }
dl { display: grid; grid-template-columns: auto 1fr; gap: 2px 12px; margin: 0 0 8px; }
dt { color: var(--muted); }
dd { margin: 0; text-align: right; font-variant-numeric: tabular-nums; }
.checks { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 3px; }
.warn { color: var(--warn); }
.actions { display: flex; flex-wrap: wrap; gap: 6px; }
.result p { margin: 0 0 6px; }
@media (max-width: 1100px) { .body { grid-template-columns: minmax(0, 1fr); } }
</style>
