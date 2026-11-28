import { onBeforeUnmount } from 'vue'

export function themeColors() {
  const css = getComputedStyle(document.documentElement)
  const v = (name) => css.getPropertyValue(name).trim()
  return {
    surface: v('--surface'), well: v('--well'), ink2: v('--ink-2'), muted: v('--muted'), grid: v('--grid'), axis: v('--axis'),
    s1: v('--series-1'), s2: v('--series-2'), s3: v('--series-3'), accent: v('--accent'),
    pos: v('--pos'), neg: v('--neg'), up: v('--up'), down: v('--down'), ink: v('--ink'),
  }
}

export function baseOptions(c) {
  return {
    autoSize: true,
    layout: { background: { type: 'solid', color: c.well }, textColor: c.muted, fontFamily: 'Inter, system-ui, sans-serif' },
    grid: { vertLines: { visible: false }, horzLines: { color: c.grid } },
    rightPriceScale: { borderColor: c.axis },
    timeScale: { borderColor: c.axis, timeVisible: true },
    crosshair: { mode: 0 },
  }
}

// Chart colours are not CSS, so re-apply them when the theme toggle fires.
export function onSchemeChange(apply) {
  window.addEventListener('themechange', apply)
  onBeforeUnmount(() => window.removeEventListener('themechange', apply))
}
