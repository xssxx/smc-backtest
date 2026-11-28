<script setup>
import { computed } from 'vue'
import { overview, RISK_PCT, START } from '../metrics'
import { num, pct, signed, tone } from '../format'
import EquityChart from './EquityChart.vue'
import FunnelCard from './FunnelCard.vue'
import Gauge from './Gauge.vue'
import Panel from './Panel.vue'
import ScoreCard from './ScoreCard.vue'
import YearTable from './YearTable.vue'

const props = defineProps({ result: Object })
const o = computed(() => overview(props.result))
const s = computed(() => props.result.summary)
const money = (x) => new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 }).format(x)
const ddLabel = (dd) => (dd < 0.1 ? 'Low risk' : dd < 0.25 ? 'Moderate risk' : 'High risk')
const span = computed(() => {
  const [a, b] = props.result.data_range.map((d) => new Date(d).toLocaleDateString('en-US', { month: 'long', day: 'numeric', year: 'numeric' }))
  return `${o.value.years.toFixed(1)} yrs · ${a} — ${b}`
})
</script>

<template>
  <div class="overview">
    <p v-if="s.trades < 30" class="banner"><strong>Small sample:</strong> {{ s.trades }} trades is too few to judge an edge — aim for 100+.</p>
    <p v-if="s.bad_data_trades" class="banner">
      <strong>Data holes:</strong> {{ s.bad_data_trades }} trades fall in Feb–Jul 2023, where the source data is missing ~717 hours
      ({{ signed(s.bad_data_r, 1) }}R).
    </p>

    <div class="grid">
      <ScoreCard class="score" :score="o.score" :grade="o.grade" :parts="o.parts" />

      <Panel title="Win rate" icon="target" :info="`Break-even win rate at ${result.params.rr}R is ${pct(o.breakeven, 0)}.`">
        <div class="well split">
          <div>
            <div class="value">{{ pct(s.win_rate) }}</div>
            <div class="small"><span class="pos">{{ o.wins }}</span> / <span class="neg">{{ o.losses }}</span> winning trades</div>
            <div class="small muted">break-even {{ pct(o.breakeven, 0) }}</div>
          </div>
          <Gauge :share="s.trades ? o.wins / s.trades : 0" :label="`${o.wins}/${s.trades}`" />
        </div>
      </Panel>

      <Panel title="Return" icon="up" :info="`Simulated: ${money(START)} start, risking ${RISK_PCT}% of balance per trade (compounding).`">
        <div class="well">
          <div class="value" :class="tone(o.totalReturn)">{{ signed(o.totalReturn * 100, 1) }}% <span class="unit">total return</span></div>
          <div class="small"><span :class="tone(o.cagr)">{{ signed(o.cagr * 100, 1) }}%</span> /yr · Sharpe {{ num(o.sharpe) }}</div>
          <div class="small muted">Simulation: {{ money(START) }} → {{ money(o.final) }}</div>
        </div>
      </Panel>

      <Panel title="Max drawdown" icon="down" info="Largest fall from a peak of the simulated account.">
        <div class="well">
          <div class="value neg">−{{ pct(s.max_drawdown, 2).replace('-', '') }}</div>
          <div class="small muted">{{ ddLabel(s.max_drawdown) }} · avg {{ signed(s.avg_r) }}R per trade</div>
        </div>
      </Panel>

      <Panel title="Profit factor" icon="bars" info="Gross profit ÷ gross loss of the simulated account. Above 1.00 is profitable.">
        <div class="well split">
          <div>
            <div class="value" :class="tone((s.profit_factor ?? 0) - 1)">{{ num(s.profit_factor) }}</div>
            <div class="small"><span class="pos">+{{ money(o.grossWin) }}</span> / <span class="neg">−{{ money(o.grossLoss) }}</span></div>
          </div>
          <Gauge :share="o.grossWin / (o.grossWin + o.grossLoss || 1)" :label="`${o.grossWin - o.grossLoss >= 0 ? '+' : '−'}${money(Math.abs(o.grossWin - o.grossLoss))}`" />
        </div>
      </Panel>

      <Panel class="wide" title="Equity curve" icon="line" :subtitle="span">
        <EquityChart :curve="o.curve" :start="START" :start-time="result.data_range[0]" />
      </Panel>

      <FunnelCard class="half" :funnel="result.funnel" />
      <YearTable class="half" :rows="result.by_year" />
    </div>
  </div>
</template>

<style scoped>
.overview { display: flex; flex-direction: column; gap: 14px; }
.banner { margin: 0; padding: 9px 14px; border-radius: 10px; border: 1px solid color-mix(in srgb, var(--warn) 40%, transparent);
  background: color-mix(in srgb, var(--warn) 10%, transparent); font-size: 13px; }
.grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
.score { grid-row: span 2; }
.wide { grid-column: 1 / -1; }
.value { font-size: 26px; font-weight: 700; line-height: 1.15; }
.unit { font-size: 11px; font-weight: 600; letter-spacing: 0.06em; text-transform: uppercase; color: var(--ink-2); }
.small { font-size: 12px; margin-top: 4px; }
.split { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
@media (max-width: 900px) {
  .grid { grid-template-columns: minmax(0, 1fr); }
  .score { grid-row: auto; }
}
</style>
