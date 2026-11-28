const DAY = 86400e3

function contributionDates(start, end, frequency) {
  if (frequency === 'none') return []
  const months = frequency === 'monthly' ? 1 : 12
  const out = []
  const d = new Date(Date.UTC(start.getUTCFullYear(), start.getUTCMonth() + months, 1))
  while (d <= end) {
    out.push(new Date(d))
    d.setUTCMonth(d.getUTCMonth() + months)
  }
  return out
}

/**
 * Replays backtest trades on a money account.
 * Trades are sequential (one position at a time), so P/L is applied at each exit.
 * Returns a time series, totals, and a per-year breakdown. Return % and drawdown are
 * time-weighted, so contributions don't count as performance.
 */
export function simulate({ trades, start, end, initial, contribution, frequency, riskMode, riskPct, riskAmount }) {
  const events = [
    ...trades
      .filter((t) => Date.parse(t.entry_time) >= start && Date.parse(t.exit_time) <= end)
      .map((t) => ({ time: new Date(t.exit_time), r: t.r })),
    ...contributionDates(start, end, frequency).map((time) => ({ time, add: contribution })),
  ].sort((a, b) => a.time - b.time || (a.add ? -1 : 1))

  let balance = initial
  let contributed = initial
  let index = 1 // time-weighted growth of $1
  let peak = 1
  let maxDd = 0
  let ruined = null
  const series = [{ time: start, balance, contributed }]
  const years = new Map()
  const year = (d) => {
    const y = d.getUTCFullYear()
    if (!years.has(y)) years.set(y, { year: y, start: balance, added: 0, profit: 0, trades: 0, index0: index })
    return years.get(y)
  }
  year(start)

  for (const e of events) {
    const y = year(e.time)
    if (e.add) {
      balance += e.add
      contributed += e.add
      y.added += e.add
    } else if (!ruined) {
      const risk = riskMode === 'percent' ? balance * riskPct / 100 : riskAmount
      const pnl = risk * e.r
      index *= 1 + pnl / balance
      balance += pnl
      y.profit += pnl
      y.trades += 1
      peak = Math.max(peak, index)
      maxDd = Math.max(maxDd, 1 - index / peak)
      if (balance <= 0) {
        ruined = e.time
        balance = 0
        index = 0
      }
    }
    y.end = balance
    y.index1 = index
    series.push({ time: e.time, balance, contributed })
  }

  const yearsRows = [...years.values()].map((y) => ({
    ...y,
    end: y.end ?? y.start,
    ret: y.index0 ? (y.index1 ?? y.index0) / y.index0 - 1 : 0,
  }))
  const spanYears = (end - start) / (365.25 * DAY)
  return {
    series,
    years: yearsRows,
    final: balance,
    contributed,
    profit: balance - contributed,
    trades: events.filter((e) => e.r !== undefined).length,
    cagr: index > 0 && spanYears > 0 ? index ** (1 / spanYears) - 1 : -1,
    totalReturn: index - 1,
    maxDrawdown: maxDd,
    ruined,
  }
}
