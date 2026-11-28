<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { getDefaults, getOptimize, getSweep, getSystems, runSystem } from './api'
import Icon from './components/Icon.vue'
import OptimizerView from './components/OptimizerView.vue'
import OverviewView from './components/OverviewView.vue'
import ParamsForm from './components/ParamsForm.vue'
import PracticeView from './components/PracticeView.vue'
import SimulatorView from './components/SimulatorView.vue'
import SweepView from './components/SweepView.vue'
import TradeChart from './components/TradeChart.vue'
import TradeMap from './components/TradeMap.vue'
import TradesTable from './components/TradesTable.vue'

const VIEWS = [
  { id: 'overview', label: 'Overview', icon: 'overview' },
  { id: 'trades', label: 'Trades', icon: 'trades' },
  { id: 'practice', label: 'Practice', icon: 'target' },
  { id: 'sweep', label: 'Parameter sweep', icon: 'sweep' },
  { id: 'optimizer', label: 'Optimizer', icon: 'optimizer' },
  { id: 'simulator', label: 'Money simulator', icon: 'simulator' },
]

const [hashSystem, hashView] = location.hash.slice(1).split('/')
const systems = ref([])
const systemId = ref(hashSystem || 'system1')
const view = ref(VIEWS.some((v) => v.id === hashView) ? hashView : 'overview')
const config = ref(null) // { params, help, options }
const params = ref(null)
const result = ref(null)
const sweeps = ref({})
const optimizations = ref({}) // system id -> data, or { missing: message }
const selected = ref(0)
const loading = ref(false)
const error = ref('')
const drawer = ref(false)
const navOpen = ref(false)
const theme = ref(readTheme())

const system = computed(() => systems.value.find((s) => s.id === systemId.value))
const viewInfo = computed(() => VIEWS.find((v) => v.id === view.value))
const selectedTrade = computed(() => result.value?.trades[selected.value])
const zoneLabel = computed(() => ({ system2: 'POI', system3: 'Range' })[systemId.value] ?? 'Zone')
const short = (s) => s.name.split(' · ')

function readTheme() {
  try { return localStorage.getItem('smc-theme') || 'dark' } catch { return 'dark' }
}
function applyTheme() {
  document.documentElement.dataset.theme = theme.value
  try { localStorage.setItem('smc-theme', theme.value) } catch { /* private mode */ }
  window.dispatchEvent(new Event('themechange'))
}
applyTheme()
watch(theme, applyTheme)

const syncHash = () => history.replaceState(null, '', `#${systemId.value}/${view.value}`)

async function run(p) {
  loading.value = true
  error.value = ''
  try {
    params.value = p
    result.value = await runSystem(systemId.value, p)
    selected.value = 0
    drawer.value = false
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}

async function selectSystem(id) {
  systemId.value = id
  navOpen.value = false
  syncHash()
  result.value = null
  error.value = ''
  try {
    config.value = await getDefaults(id)
    await loadViewData()
    await run(config.value.params)
  } catch (e) {
    error.value = e.message
  }
}

async function selectView(id) {
  view.value = id
  navOpen.value = false
  syncHash()
  await loadViewData()
}

async function loadViewData() {
  const id = systemId.value
  if (view.value === 'sweep' && !sweeps.value[id]) {
    sweeps.value[id] = await getSweep(id).catch((e) => ({ missing: e.message }))
  }
  if (view.value === 'optimizer' && !optimizations.value[id]) {
    optimizations.value[id] = await getOptimize(id).catch((e) => ({
      missing: e.message.startsWith('404') ? JSON.parse(e.message.slice(5)).detail : e.message,
    }))
  }
}

function applyCombo(row) {
  const p = Object.fromEntries(Object.keys(config.value.params).map((k) => [k, row[k] ?? config.value.params[k]]))
  selectView('overview')
  run(p)
}

window.addEventListener('hashchange', () => {
  const [id, v] = location.hash.slice(1).split('/')
  if (id && id !== systemId.value && systems.value.some((s) => s.id === id)) selectSystem(id)
  else if (v && v !== view.value && VIEWS.some((x) => x.id === v)) selectView(v)
})

onMounted(async () => {
  try {
    systems.value = await getSystems()
    if (!system.value) systemId.value = systems.value[0].id
    await selectSystem(systemId.value)
  } catch (e) {
    error.value = e.message
  }
})
</script>

<template>
  <div class="shell" :class="{ navOpen }">
    <aside class="sidebar">
      <div class="brand">
        <span class="logo"><Icon name="logo" :size="18" /></span>
        <span><strong>SMC Lab</strong><small class="muted">XAUUSD backtests</small></span>
        <button class="icon-btn close-nav" aria-label="Close menu" @click="navOpen = false"><Icon name="close" /></button>
      </div>

      <nav>
        <div class="section eyebrow">Systems</div>
        <button v-for="s in systems" :key="s.id" class="nav-item sys" :class="{ active: s.id === systemId }" @click="selectSystem(s.id)">
          <span class="badge">{{ short(s)[0].replace('System ', 'S') }}</span>
          <span class="txt"><span>{{ short(s)[0] }}</span><small class="muted">{{ short(s)[1] }}</small></span>
        </button>

        <div class="section eyebrow">Analysis</div>
        <button v-for="v in VIEWS" :key="v.id" class="nav-item" :class="{ active: v.id === view }" @click="selectView(v.id)">
          <Icon :name="v.icon" /> <span>{{ v.label }}</span>
        </button>
      </nav>

      <div class="foot">
        <div v-if="result" class="data muted">
          <div class="eyebrow">Data</div>
          XAUUSD · 1H / 5M<br />{{ result.data_range[0].slice(0, 10) }} → {{ result.data_range[1].slice(0, 10) }}
        </div>
        <button class="nav-item" @click="theme = theme === 'dark' ? 'light' : 'dark'">
          <Icon :name="theme === 'dark' ? 'sun' : 'moon'" /> <span>{{ theme === 'dark' ? 'Light mode' : 'Dark mode' }}</span>
        </button>
      </div>
    </aside>
    <div class="scrim" @click="navOpen = false" />

    <div class="main">
      <header class="topbar">
        <button class="icon-btn menu" aria-label="Open menu" @click="navOpen = true"><Icon name="menu" /></button>
        <div class="crumbs">
          <span class="muted">{{ system ? short(system)[0] : 'Systems' }}</span>
          <Icon name="chevron" :size="14" class="muted" />
          <span>{{ viewInfo.label }}</span>
          <span v-if="loading" class="spinner" aria-label="Running" />
        </div>
        <button v-if="config" class="params-btn" @click="drawer = true"><Icon name="sliders" /> Parameters</button>
      </header>

      <div class="page">
        <div v-if="system" class="title-row">
          <div>
            <h1>{{ short(system)[1] }}</h1>
            <p class="muted">{{ system.description }}</p>
          </div>
        </div>

        <p v-if="error" class="card neg">{{ error }}</p>

        <template v-if="view === 'overview'">
          <OverviewView v-if="result" :key="systemId" :result="result" :class="{ stale: loading }" />
          <p v-else class="muted">Running backtest…</p>
        </template>

        <template v-else-if="view === 'trades'">
          <div v-if="result?.trades.length" class="stack" :class="{ stale: loading }">
            <TradeMap :key="systemId" :trades="result.trades" :selected="selected" :data-range="result.data_range"
                      @select="selected = $event" />
            <TradeChart :trade="selectedTrade" :index="selected" :default-tf="result.params.timeframe ?? system?.chart_tf" :zone-label="zoneLabel" />
            <TradesTable :trades="result.trades" :selected="selected" @select="selected = $event" />
          </div>
          <p v-else class="muted">{{ result ? 'No trades with these parameters.' : 'Running backtest…' }}</p>
        </template>

        <template v-else-if="view === 'practice'">
          <PracticeView v-if="result?.trades.length" :key="systemId" :trades="result.trades"
                        :default-tf="result.params.timeframe ?? system?.chart_tf" :rr="result.params.rr" />
          <p v-else class="muted">{{ result ? 'No trades to sample from with these parameters.' : 'Running backtest…' }}</p>
        </template>

        <template v-else-if="view === 'sweep'">
          <p v-if="sweeps[systemId]?.missing" class="card muted">{{ sweeps[systemId].missing }}</p>
          <SweepView v-else-if="sweeps[systemId]" :key="systemId" :rows="sweeps[systemId]" @apply="applyCombo" />
          <p v-else class="muted">Loading sweep…</p>
        </template>

        <template v-else-if="view === 'optimizer'">
          <p v-if="optimizations[systemId]?.missing" class="card muted">{{ optimizations[systemId].missing }}</p>
          <OptimizerView v-else-if="optimizations[systemId]" :key="systemId" :data="optimizations[systemId]" @apply="applyCombo" />
          <p v-else class="muted">Loading optimisation results…</p>
        </template>

        <template v-else>
          <SimulatorView v-if="result" :key="systemId" :trades="result.trades" :data-range="result.data_range"
                         :system-name="system ? short(system)[0] : ''" />
          <p v-else class="muted">Running backtest…</p>
        </template>
      </div>
    </div>

    <div v-if="drawer" class="drawer-scrim" @click="drawer = false" />
    <aside class="drawer" :class="{ open: drawer }" aria-label="Parameters">
      <div class="drawer-head">
        <span class="eyebrow">Parameters · {{ system ? short(system)[0] : '' }}</span>
        <button class="icon-btn" aria-label="Close parameters" @click="drawer = false"><Icon name="close" /></button>
      </div>
      <ParamsForm v-if="config" :key="systemId" :defaults="config.params" :help="config.help" :options="config.options"
                  :params="params" :loading="loading" @run="run" />
    </aside>
  </div>
</template>

<style scoped>
.shell { display: grid; grid-template-columns: 236px minmax(0, 1fr); min-height: 100vh; }
.sidebar {
  position: sticky; top: 0; height: 100vh; display: flex; flex-direction: column; gap: 6px;
  background: var(--sidebar); border-right: 1px solid var(--border); padding: 14px 12px; z-index: 30;
}
.brand { display: flex; align-items: center; gap: 10px; padding: 2px 6px 14px; }
.brand strong { display: block; font-size: 15px; letter-spacing: 0.01em; }
.brand small { display: block; font-size: 11px; }
.logo {
  width: 30px; height: 30px; border-radius: 9px; display: grid; place-items: center; color: #fff;
  background: linear-gradient(135deg, var(--accent-strong), var(--accent)); box-shadow: 0 4px 14px var(--accent-soft);
}
nav { display: flex; flex-direction: column; gap: 2px; overflow-y: auto; }
.section { padding: 14px 8px 6px; font-size: 10px; color: var(--muted); }
.nav-item {
  display: flex; align-items: center; gap: 10px; width: 100%; text-align: left; background: none; border: 1px solid transparent;
  color: var(--ink-2); padding: 7px 10px; border-radius: 8px;
}
.nav-item:hover { background: var(--wash); color: var(--ink); border-color: transparent; }
.nav-item.active { background: var(--well); border-color: var(--border); color: var(--ink); }
.nav-item.sys .txt { display: flex; flex-direction: column; line-height: 1.25; min-width: 0; }
.nav-item.sys small { font-size: 11px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.badge {
  flex: none; width: 26px; height: 26px; border-radius: 7px; display: grid; place-items: center; font-size: 11px; font-weight: 700;
  background: var(--well); border: 1px solid var(--border); color: var(--ink-2);
}
.nav-item.active .badge { background: var(--accent-soft); color: var(--accent); border-color: transparent; }
.foot { margin-top: auto; display: flex; flex-direction: column; gap: 8px; }
.data { font-size: 11px; line-height: 1.5; padding: 10px; border: 1px solid var(--border); border-radius: 10px; background: var(--surface); }
.data .eyebrow { font-size: 10px; margin-bottom: 2px; }

.main { min-width: 0; display: flex; flex-direction: column; }
.topbar {
  position: sticky; top: 0; z-index: 20; display: flex; align-items: center; gap: 10px; height: 52px; padding: 0 24px;
  background: color-mix(in srgb, var(--page) 85%, transparent); backdrop-filter: blur(8px); border-bottom: 1px solid var(--border);
}
.crumbs { display: flex; align-items: center; gap: 6px; flex: 1; font-size: 13px; }
.params-btn { display: inline-flex; align-items: center; gap: 6px; }
.icon-btn { display: inline-grid; place-items: center; padding: 6px; background: none; border-color: transparent; }
.menu, .close-nav { display: none; }
.spinner {
  width: 14px; height: 14px; border-radius: 50%; border: 2px solid var(--accent-soft); border-top-color: var(--accent);
  animation: spin 0.8s linear infinite; margin-left: 6px;
}
@keyframes spin { to { transform: rotate(360deg); } }
.page { padding: 22px 24px 40px; display: flex; flex-direction: column; gap: 16px; max-width: 1360px; width: 100%; margin: 0 auto; }
.title-row h1 { font-size: 22px; letter-spacing: -0.01em; }
.title-row p { margin: 4px 0 0; font-size: 13px; }
.stack { display: flex; flex-direction: column; gap: 16px; }
.stale { opacity: 0.5; transition: opacity 0.2s; }

.drawer {
  position: fixed; top: 0; right: 0; bottom: 0; width: 360px; max-width: 100vw; z-index: 50; background: var(--sidebar);
  border-left: 1px solid var(--border); padding: 14px; overflow-y: auto; transform: translateX(100%); transition: transform 0.2s;
  display: flex; flex-direction: column; gap: 10px;
}
.drawer.open { transform: none; box-shadow: -20px 0 50px rgba(0, 0, 0, 0.35); }
.drawer-head { display: flex; justify-content: space-between; align-items: center; }
.drawer-scrim, .scrim { position: fixed; inset: 0; background: rgba(0, 0, 0, 0.45); z-index: 40; }
.scrim { display: none; z-index: 25; }

@media (max-width: 860px) {
  .shell { grid-template-columns: minmax(0, 1fr); }
  .sidebar { position: fixed; left: 0; width: 260px; transform: translateX(-100%); transition: transform 0.2s; }
  .navOpen .sidebar { transform: none; }
  .navOpen .scrim { display: block; }
  .menu, .close-nav { display: inline-grid; }
  .close-nav { margin-left: auto; }
  .topbar, .page { padding-left: 16px; padding-right: 16px; }
}
</style>
