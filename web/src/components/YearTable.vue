<script setup>
import { computed } from 'vue'
import { pct, signed, tone } from '../format'
import Panel from './Panel.vue'

const props = defineProps({ rows: Array })
const maxAbs = computed(() => Math.max(1, ...props.rows.map((r) => Math.abs(r.total_r))))
const barStyle = (r) => {
  const w = (Math.abs(r) / maxAbs.value) * 50
  return { width: `${w}%`, left: r >= 0 ? '50%' : `${50 - w}%`, background: r >= 0 ? 'var(--pos)' : 'var(--neg)' }
}
</script>

<template>
  <Panel title="By year" icon="calendar" info="Results per calendar year of entry, in R (multiples of the risk per trade).">
    <div class="table-wrap">
      <table>
        <thead>
          <tr><th>Year</th><th>Trades</th><th>Win rate</th><th>Avg R</th><th>Total R</th><th class="bar-col"></th></tr>
        </thead>
        <tbody>
          <tr v-for="r in rows" :key="r.year">
            <td>{{ r.year }}</td>
            <td>{{ r.trades }}</td>
            <td>{{ pct(r.win_rate, 0) }}</td>
            <td :class="tone(r.avg_r)">{{ signed(r.avg_r) }}</td>
            <td :class="tone(r.total_r)">{{ signed(r.total_r, 1) }}</td>
            <td class="bar-col" :title="`${signed(r.total_r, 1)}R`">
              <div class="track"><div class="zero" /><div class="bar" :style="barStyle(r.total_r)" /></div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </Panel>
</template>

<style scoped>
.bar-col { width: 35%; min-width: 120px; }
.track { position: relative; height: 12px; }
.zero { position: absolute; left: 50%; top: -3px; bottom: -3px; width: 1px; background: var(--axis); }
.bar { position: absolute; top: 0; height: 100%; border-radius: 3px; }
</style>
