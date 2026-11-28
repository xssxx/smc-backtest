<script setup>
import { createChart } from 'lightweight-charts'
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { baseOptions, onSchemeChange, themeColors } from '../chartTheme'
import { pct, tone } from '../format'
import { simulate } from '../simulate'

const props = defineProps({ trades: Array, dataRange: Array, systemName: String })

const money = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 })
const fmt = (x) => money.format(x)

const form = reactive({
  initial: 10000,
  contribution: 500,
  frequency: 'monthly',
  riskMode: 'percent',
  riskPct: 1,
  riskAmount: 100,
  start: props.dataRange[0].slice(0, 10),
  end: props.dataRange[1].slice(0, 10),
})

const opts = (frequency) => ({
  trades: props.trades,
  start: new Date(`${form.start}T00:00:00Z`),
  end: new Date(`${form.end}T23:59:59Z`),
  initial: form.initial || 0,
  contribution: form.contribution || 0,
  frequency,
  riskMode: form.riskMode,
  riskPct: form.riskPct || 0,
  riskAmount: form.riskAmount || 0,
})
const sim = computed(() => simulate(opts(form.frequency)))
const solo = computed(() => simulate(opts('none')))

const tiles = computed(() => {
  const s = sim.value
  return [
    { label: 'Final balance', value: fmt(s.final), cls: tone(s.profit) },
    { label: 'You put in', value: fmt(s.contributed), note: `${fmt(form.initial)} + contributions` },
    { label: 'Profit', value: `${s.profit >= 0 ? '+' : '−'}${fmt(Math.abs(s.profit))}`, cls: tone(s.profit) },
    { label: 'Without contributions', value: fmt(solo.value.final), note: `from ${fmt(form.initial)} alone`, cls: tone(solo.value.final - form.initial) },
    { label: 'Strategy return / yr', value: pct(s.cagr), note: 'time-weighted (CAGR)', cls: tone(s.cagr) },
    { label: 'Max drawdown', value: pct(s.maxDrawdown), note: `${s.trades} trades` },
  ]
})

// chart
const el = ref(null)
const legend = ref(null)
let chart, withLine, soloLine, inLine

const toPoints = (series, key) => {
  const byTime = new Map()
  for (const p of series) byTime.set(Math.floor(p.time / 1000), p[key])
  return [...byTime].map(([time, value]) => ({ time, value }))
}

function applyTheme() {
  const c = themeColors()
  chart.applyOptions({ ...baseOptions(c), timeScale: { ...baseOptions(c).timeScale, timeVisible: false } })
  withLine.applyOptions({ color: c.s1 })
  soloLine.applyOptions({ color: c.s3 })
  inLine.applyOptions({ color: c.s2 })
}

function draw() {
  withLine.setData(toPoints(sim.value.series, 'balance'))
  soloLine.setData(toPoints(solo.value.series, 'balance'))
  inLine.setData(toPoints(sim.value.series, 'contributed'))
  chart.timeScale().fitContent()
  legend.value = null
}

onMounted(() => {
  chart = createChart(el.value, {})
  const priceFormat = { type: 'custom', formatter: fmt }
  withLine = chart.addLineSeries({ lineWidth: 2, priceLineVisible: false, priceFormat })
  soloLine = chart.addLineSeries({ lineWidth: 2, priceLineVisible: false, priceFormat })
  inLine = chart.addLineSeries({ lineWidth: 2, lineType: 1, priceLineVisible: false, lastValueVisible: false, priceFormat })
  applyTheme()
  draw()
  chart.subscribeCrosshairMove((p) => {
    if (!p.time) return (legend.value = null)
    legend.value = {
      date: new Date(p.time * 1000).toISOString().slice(0, 10),
      with: p.seriesData.get(withLine)?.value,
      solo: p.seriesData.get(soloLine)?.value,
      in: p.seriesData.get(inLine)?.value,
    }
  })
})
watch([sim, solo], draw)
onSchemeChange(applyTheme)
onBeforeUnmount(() => chart.remove())
</script>

<template>
  <div class="sim">
    <form class="card inputs" @submit.prevent>
      <h2>Money simulator</h2>
      <p class="muted small">Replays the {{ trades.length }} trades from {{ systemName }} (current parameters) on an account.</p>
      <label><span>Starting balance ($)</span><input v-model.number="form.initial" type="number" min="0" step="1000" /></label>
      <label>
        <span>Contributions</span>
        <select v-model="form.frequency">
          <option value="none">None</option>
          <option value="monthly">Monthly</option>
          <option value="yearly">Yearly</option>
        </select>
      </label>
      <label v-if="form.frequency !== 'none'">
        <span>Amount per {{ form.frequency === 'monthly' ? 'month' : 'year' }} ($)</span>
        <input v-model.number="form.contribution" type="number" min="0" step="100" />
      </label>
      <label>
        <span>Position sizing</span>
        <select v-model="form.riskMode">
          <option value="percent">Risk % of balance (compounding)</option>
          <option value="fixed">Fixed $ risk per trade</option>
        </select>
      </label>
      <label v-if="form.riskMode === 'percent'">
        <span>Risk per trade (%)</span><input v-model.number="form.riskPct" type="number" min="0" max="100" step="0.25" />
        <small class="muted">Loss at the stop. 1R = this % of the balance.</small>
      </label>
      <label v-else>
        <span>Risk per trade ($)</span><input v-model.number="form.riskAmount" type="number" min="0" step="10" />
      </label>
      <div class="dates">
        <label><span>From</span><input v-model="form.start" type="date" :min="dataRange[0].slice(0, 10)" :max="form.end" /></label>
        <label><span>To</span><input v-model="form.end" type="date" :min="form.start" :max="dataRange[1].slice(0, 10)" /></label>
      </div>
      <p class="muted small">Hypothetical backtest results, not a forecast. Costs: the strategy's spread setting only.</p>
    </form>

    <div class="results">
      <p v-if="sim.ruined" class="warning"><strong>⚠ Account blown:</strong> balance hit $0 on {{ sim.ruined.toISOString().slice(0, 10) }}.</p>
      <div class="tiles">
        <div v-for="t in tiles" :key="t.label" class="card tile">
          <div class="label muted">{{ t.label }}</div>
          <div class="value" :class="t.cls">{{ t.value }}</div>
          <div v-if="t.note" class="note muted">{{ t.note }}</div>
        </div>
      </div>

      <div class="card">
        <div class="head">
          <h2>Account balance</h2>
          <div class="legend">
            <span><i class="sw s1" />With contributions <b v-if="legend">{{ fmt(legend.with ?? 0) }}</b></span>
            <span><i class="sw s3" />Without contributions <b v-if="legend">{{ fmt(legend.solo ?? 0) }}</b></span>
            <span><i class="sw s2 step" />Money put in <b v-if="legend">{{ fmt(legend.in ?? 0) }}</b></span>
            <span v-if="legend" class="muted">{{ legend.date }}</span>
          </div>
        </div>
        <div ref="el" class="chart" />
      </div>

      <div class="card">
        <h2>Year by year</h2>
        <div class="table-wrap">
          <table>
            <thead>
              <tr><th>Year</th><th>Start</th><th>Added</th><th>Profit</th><th>End</th><th>Return</th><th>Trades</th></tr>
            </thead>
            <tbody>
              <tr v-for="y in sim.years" :key="y.year">
                <td>{{ y.year }}</td>
                <td>{{ fmt(y.start) }}</td>
                <td>{{ fmt(y.added) }}</td>
                <td :class="tone(y.profit)">{{ y.profit >= 0 ? '+' : '−' }}{{ fmt(Math.abs(y.profit)) }}</td>
                <td>{{ fmt(y.end) }}</td>
                <td :class="tone(y.ret)">{{ pct(y.ret) }}</td>
                <td>{{ y.trades }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.sim { display: grid; grid-template-columns: 270px minmax(0, 1fr); gap: 16px; align-items: start; }
.inputs { display: flex; flex-direction: column; gap: 12px; position: sticky; top: 16px; }
label { display: flex; flex-direction: column; gap: 3px; }
label span { font-weight: 500; }
select {
  font: inherit; padding: 5px 8px; border: 1px solid var(--border); border-radius: 6px;
  background: var(--page); color: var(--ink);
}
.dates { display: flex; flex-direction: column; gap: 12px; }
.small, small { font-size: 11px; line-height: 1.35; margin: 0; }
.results { display: flex; flex-direction: column; gap: 16px; }
.tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(160px, 1fr)); gap: 10px; }
.tile { padding: 12px 14px; }
.label { font-size: 12px; }
.value { font-size: 22px; font-weight: 600; margin-top: 2px; }
.note { font-size: 11px; }
.head { display: flex; flex-wrap: wrap; gap: 6px 16px; justify-content: space-between; align-items: baseline; margin-bottom: 8px; }
.legend { display: flex; flex-wrap: wrap; gap: 4px 14px; font-size: 12px; color: var(--ink-2); }
.legend span { display: inline-flex; align-items: center; gap: 6px; }
.sw { display: inline-block; width: 14px; height: 2px; border-radius: 1px; }
.sw.s1 { background: var(--series-1); }
.sw.s2 { background: var(--series-2); }
.sw.s3 { background: var(--series-3); }
.chart { height: 340px; }
h2 + .table-wrap { margin-top: 8px; }
.warning { margin: 0; padding: 8px 12px; border-left: 3px solid var(--warn); background: var(--wash); border-radius: 4px; }
@media (max-width: 760px) {
  .sim { grid-template-columns: minmax(0, 1fr); }
  .inputs { position: static; }
}
</style>
