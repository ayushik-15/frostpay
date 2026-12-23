import { useEffect, useState } from 'react'

export const API = (import.meta.env.VITE_API_URL || 'https://frostpay-backend.onrender.com').replace(/\/$/, '')

export async function api(path, body) {
  let res
  try {
    res = await fetch(API + path, {
      method: body ? 'POST' : 'GET',
      headers: body && { 'Content-Type': 'application/json' },
      body: body && JSON.stringify(body),
      signal: AbortSignal.timeout(25000),
    })
  } catch { throw { status: 0 } }
  if (!res.ok) throw { status: res.status }
  return res.json()
}

export function useLive() {
  const [live, setLive] = useState({ connected: false, tick: 0 })
  useEffect(() => {
    let ws, timer, closed = false
    const open = () => {
      ws = new WebSocket(API.replace(/^http/, 'ws') + '/ws')
      ws.onopen = () => setLive((s) => ({ ...s, connected: true }))
      ws.onclose = () => {
        setLive((s) => ({ ...s, connected: false }))
        if (!closed) timer = setTimeout(open, 2000)
      }
      ws.onmessage = (e) => {
        const { type, data } = JSON.parse(e.data)
        if (type === 'snapshot') return setLive((s) => ({ ...s, ...data['CH-04'] }))
        if (data.chamber_id && data.chamber_id !== 'CH-04') return
        setLive((s) =>
          type === 'telemetry' ? { ...s, latest: data }
          : type === 'breach' ? { ...s, breach: data }
          : type === 'status' ? { ...s, status: data.status }
          : { ...s, tick: s.tick + 1 })
      }
    }
    open()
    return () => { closed = true; clearTimeout(timer); ws.close() }
  }, [])
  return live
}

export function usePoll(path, ms, tick) {
  const [data, setData] = useState(null)
  useEffect(() => {
    let on = true
    setData(null)
    if (!path) return
    const load = () => api(path).then((d) => on && setData(d)).catch(() => {})
    load()
    const id = setInterval(load, ms)
    return () => { on = false; clearInterval(id) }
  }, [path, ms])
  useEffect(() => { if (path && tick) api(path).then(setData).catch(() => {}) }, [tick])
  return data
}
