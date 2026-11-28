<script setup>
import { computed, ref } from 'vue'
import { num, pct, signed, tone } from '../format'

const props = defineProps({ data: Object })
const emit = defineEmits(['apply'])

const rule = ref('mean')
const s = computed(() => props.data.summary)
const wf = computed(() => props.data.walk_forward.find((r) => r.rule === rule.value))
const allRulesLose = computed(() => props.data.walk_forward.every((r) => r.avg_r < 0))
const label = (k) => k.replace(/_/g, ' ').replace(/\bltf\b/, '5M').replace(/\b(atr|mss|rr)\b/g, (m) => m.toUpperCase())

// diverging cell tint: blue for +R, red for -R, strength capped at |0.5R|
const heat = (v) => {
  if (v == null) return {}
  const a = Math.min(Math.abs(v) / 0.5, 1) * 45
  return { background: `color-mix(in srgb, ${v >= 0 ? 'var(--pos)' : 'var(--neg)'} ${a}%, transparent)` }
}
const bar = (v, max) => {
  const w = Math.min(Math.abs(v) / max, 1) * 50
  return { width: `${w}%`, left: v >= 0 ? '50%' : `${50 - w}%`, background: v >= 0 ? 'var(--pos)' : 'var(--neg)' }
}
const wfMax = computed(() => Math.max(0.25, ...wf.value.years.map((y) => Math.abs(y.test_avg_r ?? 0))))
const impMax = computed(() => Math.max(0.05, ...Object.values(props.data.importance).flat().map((v) => Math.abs(v.mean))))
</script>

<template>
  <div class="opt">
    <div class="card intro">
      <h2>Cross-validated grid search</h2>
      <ul class="secondary">
        <li>
          <strong>{{ s.combos.toLocaleString() }}</strong> parameter combinations, each backtested once. Every calendar year
          is a fold: a combo's <em>CV score</em> is its avg R per trade averaged over {{ data.cv_years[0] }}–{{ data.cv_years.at(-1) }}
          (like sklearn's <code>mean_test_score</code>).
        </li>
        <li><strong>{{ data.holdout }}</strong> is a holdout year, never used to rank.</li>
        <li>
          <strong>Walk-forward</strong> is the honest test: each year, pick the best combo using only earlier years, then
          trade it blind. If optimising worked, these picks would make money.
        </li>
      </ul>
      <p v-if="allRulesLose" class="verdict">
        <strong>⚠ Verdict: no robust edge.</strong> Every selection rule loses money out of sample, and the best in-sample
        combo is within luck (t ≈ {{ num(s.best_t_stat, 1) }}; with this many combos tried, ~3.5+ would be needed).
      </p>
      <p v-else class="verdict good">
        <strong>Some selection rules make money out of sample.</strong> Check trade counts and year-to-year consistency before trusting it.
      </p>
    </div>

    <div class="tiles">
      <div class="card tile">
        <div class="label muted">Combos tested</div>
        <div class="value">{{ s.eligible.toLocaleString() }}</div>
        <div class="note muted">of {{ s.combos.toLocaleString() }} had ≥ {{ data.min_trades_per_year }} trades every year</div>
      </div>
      <div class="card tile">
        <div class="label muted">Positive CV score</div>
        <div class="value">{{ s.positive_mean }}</div>
        <div class="note muted">{{ pct(s.positive_mean / s.eligible) }} of combos · median {{ signed(s.median_score) }}R</div>
      </div>
      <div class="card tile">
        <div class="label muted">Positive every year</div>
        <div class="value" :class="s.positive_all_years ? 'pos' : 'neg'">{{ s.positive_all_years }}</div>
        <div class="note muted">combos profitable in all {{ data.cv_years.length }} CV years</div>
      </div>
      <div class="card tile">
        <div class="label muted">Best CV score</div>
        <div class="value" :class="tone(s.best_score)">{{ signed(s.best_score) }}R</div>
        <div class="note muted">t ≈ {{ num(s.best_t_stat, 1) }} (not significant)</div>
      </div>
      <div class="card tile">
        <div class="label muted">Walk-forward result</div>
        <div class="value" :class="tone(wf.avg_r)">{{ signed(wf.avg_r) }}R</div>
        <div class="note muted">per trade, {{ wf.trades }} out-of-sample trades</div>
      </div>
    </div>

    <div class="card">
      <div class="head">
        <h2>Walk-forward: pick on the past, trade the next year</h2>
        <div class="seg" role="group" aria-label="Selection rule">
          <button v-for="r in data.walk_forward" :key="r.rule" type="button" :class="{ primary: rule === r.rule }"
                  :title="r.label" @click="rule = r.rule">{{ r.label.replace(/ \(.*\)/, '') }}</button>
        </div>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Test year</th><th>Chosen using</th><th>Score when chosen</th><th>Trades</th><th>Result in test year</th>
              <th class="bar-col"></th><th>Median combo</th><th>Beat % of combos</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="y in wf.years" :key="y.test_year">
              <td>{{ y.test_year }}<span v-if="y.test_year === data.holdout" class="muted"> (holdout)</span></td>
              <td>{{ y.train }}</td>
              <td :class="tone(y.train_score)">{{ signed(y.train_score) }}R</td>
              <td>{{ y.test_trades }}</td>
              <td :class="tone(y.test_avg_r)"><strong>{{ signed(y.test_avg_r) }}R</strong></td>
              <td class="bar-col"><div class="track"><div class="zero" /><div class="bar" :style="bar(y.test_avg_r ?? 0, wfMax)" /></div></td>
              <td :class="tone(y.all_combos_median_avg_r)">{{ signed(y.all_combos_median_avg_r) }}R</td>
              <td>{{ pct(y.pick_percentile_in_test, 0) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="secondary note-line">
        Compare the score when chosen with the result: high in-sample scores that turn negative next year are overfitting.
        "Beat % of combos" near random (spread around 50%) means past rank doesn't predict future rank.
      </p>
      <div class="rules">
        <div v-for="r in data.walk_forward" :key="r.rule" class="rule" :class="{ on: r.rule === rule }">
          <span class="muted">{{ r.label }}</span>
          <strong :class="tone(r.avg_r)">{{ signed(r.avg_r) }}R/trade</strong>
          <span class="muted">{{ r.trades }} trades · {{ signed(r.total_r, 1) }}R</span>
        </div>
      </div>
    </div>

    <div class="card">
      <h2>Top combos by CV score <span class="muted">— avg R per trade each year; click a row to backtest it</span></h2>
      <div class="table-wrap">
        <table class="top">
          <thead>
            <tr>
              <th>#</th>
              <th>CV score</th><th>Std</th>
              <th v-for="y in data.years" :key="y" :class="{ hold: y === data.holdout }">{{ y === data.holdout ? `${y} hold` : y }}</th>
              <th v-for="k in data.keys" :key="k" class="param-col">{{ label(k) }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(row, i) in data.top" :key="row.combo" @click="emit('apply', row)">
              <td>{{ i + 1 }}</td>
              <td :class="tone(row.mean_score)"><strong>{{ signed(row.mean_score) }}</strong></td>
              <td>{{ num(row.std_score) }}</td>
              <td v-for="y in data.years" :key="y" class="cell" :class="{ hold: y === data.holdout }" :style="heat(row[`avg_${y}`])"
                  :title="`${row[`n_${y}`]} trades`">{{ signed(row[`avg_${y}`]) }}</td>
              <td v-for="k in data.keys" :key="k" class="param-col">{{ String(row[k]) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="secondary note-line">Blue = profitable year, red = losing year. Even the top combos alternate colours year to year.</p>
    </div>

    <div class="card">
      <h2>Which parameters matter? <span class="muted">— mean CV score across all combos with that value, and the best one</span></h2>
      <div class="imp">
        <div v-for="(vals, k) in data.importance" :key="k" class="param">
          <div class="pname">{{ label(k) }}</div>
          <div v-for="v in vals" :key="String(v.value)" class="prow" :title="`best ${signed(v.best)}R · ${v.count} combos`">
            <span class="pval">{{ String(v.value) }}</span>
            <div class="track"><div class="zero" /><div class="bar" :style="bar(v.mean, impMax)" /></div>
            <span :class="tone(v.mean)">{{ signed(v.mean) }}</span>
            <span class="best muted">best {{ signed(v.best) }}</span>
          </div>
        </div>
      </div>
      <p class="secondary note-line">If one value were clearly better, its bar would sit apart from the others. Here every value averages below zero.</p>
    </div>
  </div>
</template>

<style scoped>
.opt { display: flex; flex-direction: column; gap: 16px; }
.intro ul { margin: 8px 0; padding-left: 18px; display: flex; flex-direction: column; gap: 4px; }
code { font-size: 12px; }
.verdict { margin: 10px 0 0; padding: 8px 12px; border-left: 3px solid var(--warn); background: var(--wash); border-radius: 4px; }
.verdict.good { border-left-color: var(--pos); }
.tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); gap: 10px; }
.tile { padding: 12px 14px; }
.label { font-size: 12px; }
.value { font-size: 22px; font-weight: 600; margin-top: 2px; }
.note { font-size: 11px; }
.head { display: flex; flex-wrap: wrap; gap: 8px 16px; justify-content: space-between; align-items: center; margin-bottom: 8px; }
.seg { display: flex; flex-wrap: wrap; }
.seg button { padding: 3px 10px; font-size: 12px; border-radius: 0; margin-left: -1px; }
.seg button:first-child { border-radius: 6px 0 0 6px; }
.seg button:last-child { border-radius: 0 6px 6px 0; }
.bar-col { width: 22%; min-width: 110px; }
.track { position: relative; height: 12px; }
.zero { position: absolute; left: 50%; top: -3px; bottom: -3px; width: 1px; background: var(--axis); }
.bar { position: absolute; top: 0; height: 100%; border-radius: 3px; }
.note-line { font-size: 12px; margin: 10px 0 0; }
.rules { display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 8px; margin-top: 12px; }
.rule { display: flex; flex-direction: column; gap: 2px; padding: 8px 10px; border: 1px solid var(--border); border-radius: 8px; font-size: 12px; }
.rule.on { box-shadow: inset 3px 0 0 var(--series-1); }
.rule strong { font-size: 15px; }
h2 .muted { font-weight: 400; font-size: 12px; }
h2 + .table-wrap { margin-top: 8px; }
.top tbody tr { cursor: pointer; }
.top tbody tr:hover td:not(.cell) { background: var(--wash); }
.top th, .top td { padding: 5px 6px; font-size: 12px; }
.cell { text-align: center; color: var(--ink); }
th.hold, td.hold { border-left: 2px dashed var(--axis); border-right: 2px dashed var(--axis); }
.param-col { color: var(--ink-2); }
.imp { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 14px 24px; margin-top: 10px; }
.pname { font-weight: 500; margin-bottom: 4px; }
.prow { display: grid; grid-template-columns: 40px minmax(0, 1fr) 44px 66px; gap: 8px; align-items: center; font-size: 12px; margin: 3px 0; }
.prow span:nth-child(3), .prow .best { text-align: right; }
.pval { color: var(--ink-2); }
</style>
