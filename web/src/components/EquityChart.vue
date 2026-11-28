<script setup>
import { createChart } from 'lightweight-charts'
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { baseOptions, onSchemeChange, themeColors } from '../chartTheme'
import { toUnix } from '../format'

const props = defineProps({ curve: Array, start: Number, startTime: String })
const el = ref(null)
const readout = ref('')
let chart, area, finalLabel = ''
const money = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 })

function points() {
  const byTime = new Map([[toUnix(props.startTime), props.start]])
  for (const p of props.curve) byTime.set(toUnix(p.time), p.balance) // same-second exits collapse
  return [...byTime].sort((a, b) => a[0] - b[0]).map(([time, value]) => ({ time, value }))
}

function applyTheme() {
  const c = themeColors()
  chart.applyOptions({ ...baseOptions(c), timeScale: { ...baseOptions(c).timeScale, timeVisible: false } })
  area.applyOptions({ lineColor: c.accent, topColor: c.accent + '55', bottomColor: c.accent + '05' })
}

function setData() {
  const data = points()
  area.setData(data)
  chart.timeScale().fitContent()
  finalLabel = money.format(data.at(-1).value)
  readout.value = finalLabel
}

onMounted(() => {
  chart = createChart(el.value, {})
  area = chart.addAreaSeries({ lineWidth: 2, priceLineVisible: false, priceFormat: { type: 'custom', formatter: (v) => money.format(v) } })
  applyTheme()
  setData()
  chart.subscribeCrosshairMove((p) => {
    const d = p.seriesData.get(area)
    readout.value = d ? `${money.format(d.value)} · ${new Date(p.time * 1000).toISOString().slice(0, 10)}` : finalLabel
  })
})
onSchemeChange(applyTheme)
watch(() => props.curve, setData)
onBeforeUnmount(() => chart.remove())

defineExpose({ readout })
</script>

<template>
  <div class="eq">
    <div class="readout secondary">{{ readout }}</div>
    <div ref="el" class="chart" />
  </div>
</template>

<style scoped>
.eq { position: relative; }
.readout { position: absolute; z-index: 2; left: 12px; top: 8px; font-size: 12px; }
.chart { height: 280px; border-radius: 10px; overflow: hidden; }
</style>
