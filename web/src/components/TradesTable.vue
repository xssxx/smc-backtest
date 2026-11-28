<script setup>
import { dateTime, num, signed, tone } from '../format'

defineProps({ trades: Array, selected: Number })
const emit = defineEmits(['select'])
const REASONS = { stop: 'Stop', target: 'Target', opposite_bos: 'Opposite 1H BOS', opposite_mss: 'Opposite 5M MSS' }
</script>

<template>
  <div class="card">
    <h2>Trades <span class="muted">— click a row to see it on the chart</span></h2>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>#</th><th>Side</th><th>Entry time (UTC)</th><th>Entry</th><th>Stop</th><th>Target</th>
            <th>Exit time</th><th>Exit</th><th>Reason</th><th>R</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(t, i) in trades" :key="t.entry_time" :class="{ active: i === selected }" @click="emit('select', i)">
            <td>{{ i + 1 }} <span v-if="t.bad_data" class="flag" title="Feb–Jul 2023: source data has holes">⚠</span></td>
            <td>{{ t.direction === 1 ? '▲ Long' : '▼ Short' }}</td>
            <td>{{ dateTime(t.entry_time) }}</td>
            <td>{{ num(t.entry) }}</td>
            <td>{{ num(t.stop) }}</td>
            <td>{{ num(t.target) }}</td>
            <td>{{ dateTime(t.exit_time) }}</td>
            <td>{{ num(t.exit) }}</td>
            <td>{{ REASONS[t.reason] ?? t.reason }}</td>
            <td :class="tone(t.r)"><strong>{{ signed(t.r) }}</strong></td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<style scoped>
h2 { margin-bottom: 8px; }
h2 .muted { font-weight: 400; font-size: 12px; }
tbody tr { cursor: pointer; }
tbody tr:hover { background: var(--wash); }
tr.active { background: var(--wash); box-shadow: inset 3px 0 0 var(--series-1); }
.flag { color: var(--warn); }
</style>
