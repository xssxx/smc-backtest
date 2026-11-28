async function request(path, options) {
  const res = await fetch(path, options)
  if (!res.ok) throw new Error(`${res.status}: ${await res.text()}`)
  return res.json()
}

export const getSystems = () => request('/api/systems')
export const getDefaults = (system) => request(`/api/${system}/defaults`)
export const getSweep = (system) => request(`/api/${system}/sweep`)
export const getOptimize = (system) => request(`/api/${system}/optimize`)
export const getCandles = (tf, start, end, limit = 6000) =>
  request(`/api/candles?tf=${tf}&limit=${limit}&start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}`)
export const runSystem = (system, params) =>
  request(`/api/${system}/run`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(params),
  })
