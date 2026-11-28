// Overview metrics from a backtest result, simulated on START dollars at RISK_PCT per trade (compounding).
export const START = 10000
export const RISK_PCT = 1

const clamp = (x) => Math.max(0, Math.min(100, x))
const YEAR = 365.25 * 86400e3

export function overview(result) {
  const trades = [...result.trades].sort((a, b) => Date.parse(a.exit_time) - Date.parse(b.exit_time))
  const s = result.summary
  const rr = result.params.rr

  let balance = START
  let grossWin = 0, grossLoss = 0
  const monthly = new Map()
  const curve = []
  for (const t of trades) {
    const pnl = balance * RISK_PCT / 100 * t.r
    pnl > 0 ? (grossWin += pnl) : (grossLoss += -pnl)
    const m = t.exit_time.slice(0, 7)
    monthly.set(m, (monthly.get(m) ?? 1) * (1 + pnl / balance))
    balance += pnl
    curve.push({ time: t.exit_time, balance })
  }

  const [start, end] = result.data_range.map(Date.parse)
  const years = (end - start) / YEAR
  const growth = balance / START
  const cagr = growth > 0 ? growth ** (1 / years) - 1 : -1

  // monthly returns incl. months without trades (0%), for Sharpe
  const rets = []
  for (let d = new Date(start); d <= end; d.setUTCMonth(d.getUTCMonth() + 1)) {
    rets.push((monthly.get(d.toISOString().slice(0, 7)) ?? 1) - 1)
  }
  const mean = rets.reduce((a, b) => a + b, 0) / rets.length
  const sd = Math.sqrt(rets.reduce((a, b) => a + (b - mean) ** 2, 0) / Math.max(1, rets.length - 1))
  const sharpe = sd ? (mean / sd) * Math.sqrt(12) : 0

  const yearsPos = result.by_year.filter((y) => y.total_r > 0).length
  const consistency = result.by_year.length ? yearsPos / result.by_year.length : 0
  const breakeven = 1 / (1 + rr)
  const pf = s.profit_factor ?? (s.trades ? 99 : 0)

  // Each component maps to 0-100 where 50 ≈ break-even / neutral.
  const parts = [
    { key: 'return', label: 'Annualized return', value: clamp(50 + cagr * 250), hint: '+20%/yr = 100, 0% = 50' },
    { key: 'sharpe', label: 'Sharpe ratio', value: clamp(50 + sharpe * 25), hint: '2.0 = 100, 0 = 50' },
    { key: 'dd', label: 'Max drawdown', value: clamp(100 - s.max_drawdown * 250), hint: '0% = 100, 20% = 50' },
    { key: 'pf', label: 'Profit factor', value: clamp(50 + (pf - 1) * 100), hint: '1.5 = 100, 1.0 = 50' },
    { key: 'consistency', label: 'Consistency', value: consistency * 100, hint: 'share of profitable years' },
    { key: 'win', label: 'Win rate', value: clamp(50 + (s.win_rate - breakeven) * 200), hint: `vs break-even ${(breakeven * 100).toFixed(0)}% at ${rr}R` },
    { key: 'n', label: 'Number of trades', value: clamp((s.trades / 300) * 100), hint: '300+ trades = 100' },
  ]
  const score = parts.reduce((a, p) => a + p.value, 0) / parts.length
  const grade = score >= 70 ? 'Strong' : score >= 55 ? 'Good' : score >= 40 ? 'Fair' : 'Weak'

  return {
    score, grade, parts, cagr, sharpe, consistency, breakeven, years, curve,
    final: balance, totalReturn: growth - 1, grossWin, grossLoss,
    wins: trades.filter((t) => t.r > 0).length, losses: trades.filter((t) => t.r <= 0).length,
  }
}
