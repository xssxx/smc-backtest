<script setup>
import { createChart } from 'lightweight-charts'
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { getCandles } from '../api'
import { baseOptions, onSchemeChange, themeColors } from '../chartTheme'
import { dateTime, signed, toUnix } from '../format'

const props = defineProps({ trades: Array, selected: Number, dataRange: Array })
const emit = defineEmits(['select'])
const el = ref(null)
const tip = ref(null)
let chart, candles, bars = []

const STEP = 4 * 3600
const snap = (iso) => Math.floor(toUnix(iso) / STEP) * STEP

function applyTheme() {
  const c = themeColors()
  chart.applyOptions(baseOptions(c))
  candles.applyOptions({ upColor: c.up, downColor: c.down, wickUpColor: c.up, wickDownColor: c.down, borderVisible: false })
  return c
}

function drawMarkers() {
  const c = themeColors()
  const markers = props.trades.map((t, i) => {
    const sel = i === props.selected
    return {
      time: snap(t.entry_time),
      position: t.direction === 1 ? 'belowBar' : 'aboveBar',
      color: t.r > 0 ? c.pos : c.neg,
      shape: sel ? (t.direction === 1 ? 'arrowUp' : 'arrowDown') : 'circle',
      size: sel ? 2 : 1,
      text: sel ? `#${i + 1}` : '',
    }
  })
  candles.setMarkers(markers.sort((a, b) => a.time - b.time))
}

function focusSelected() {
  const t = props.trades[props.selected]
  if (!t || !bars.length) return
  const i = bars.findIndex((b) => b.time >= snap(t.entry_time))
  const range = chart.timeScale().getVisibleLogicalRange()
  const half = range ? (range.to - range.from) / 2 : 120
  if (!range || i < range.from || i > range.to) chart.timeScale().setVisibleLogicalRange({ from: i - half, to: i + half })
}

// trades whose entry falls in the 4H bar under the cursor
const tradesAt = (time) => props.trades.map((t, i) => ({ t, i })).filter(({ t }) => snap(t.entry_time) === time)

onMounted(async () => {
  chart = createChart(el.value, {})
  candles = chart.addCandlestickSeries({ priceLineVisible: false, lastValueVisible: false })
  applyTheme()
  chart.subscribeClick((p) => {
    const hit = p.time && tradesAt(p.time)
    if (hit?.length) emit('select', hit[0].i)
  })
  chart.subscribeCrosshairMove((p) => {
    const hit = p.time && p.point ? tradesAt(p.time) : []
    tip.value = hit.length ? { x: p.point.x, y: p.point.y, items: hit } : null
    el.value.style.cursor = hit.length ? 'pointer' : ''
  })
  bars = await getCandles('h4', props.dataRange[0], props.dataRange[1], 20000)
  candles.setData(bars)
  drawMarkers()
  chart.timeScale().setVisibleLogicalRange({ from: bars.length - 360, to: bars.length })
  focusSelected()
})
watch(() => props.trades, drawMarkers)
watch(() => props.selected, () => { drawMarkers(); focusSelected() })
onSchemeChange(() => { applyTheme(); drawMarkers() })
onBeforeUnmount(() => chart.remove())
</script>

<template>
  <div class="card">
    <div class="head">
      <h2>All trades · 4H <span class="muted">— each dot is an entry (green win, red loss); click one to see why it was taken</span></h2>
    </div>
    <div class="wrap">
      <div ref="el" class="chart" />
      <div v-if="tip" class="tip card" :style="{ left: `${tip.x + 14}px`, top: `${tip.y + 14}px` }">
        <div v-for="{ t, i } in tip.items" :key="i">
          <strong>#{{ i + 1 }}</strong> {{ t.direction === 1 ? 'Long' : 'Short' }} {{ dateTime(t.entry_time) }}
          <span :class="t.r > 0 ? 'pos' : 'neg'">{{ signed(t.r) }}R</span>
        </div>
        <div class="muted">click to open</div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.head { margin-bottom: 8px; }
h2 .muted { font-weight: 400; font-size: 12px; }
.wrap { position: relative; }
.chart { height: 300px; }
.tip { position: absolute; z-index: 2; padding: 6px 10px; font-size: 12px; pointer-events: none; white-space: nowrap; }
</style>
