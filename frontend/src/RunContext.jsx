import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { get, post, wsUrl } from './api'

const Ctx = createContext(null)
export const useRun = () => useContext(Ctx)

export const AGENT_META = {
  orchestrator: { label: 'Orchestrator', role: 'Plans & routes', color: '#a78bfa' },
  scout: { label: 'Scout', role: 'Collects from the web', color: '#22d3ee' },
  distiller: { label: 'Distiller', role: 'Dedupes & structures', color: '#38bdf8' },
  verifier: { label: 'Verifier', role: 'Fact-checks', color: '#f472b6' },
  chronicle: { label: 'Chronicle', role: 'Memory & forecasts', color: '#fbbf24' },
  commute: { label: 'Commute', role: 'Route, rain, traffic', color: '#34d399' },
  wealth: { label: 'Wealth', role: 'Portfolio & markets', color: '#10b981' },
  techradar: { label: 'Tech Radar', role: 'AI/ML & dev tools', color: '#60a5fa' },
  advisor: { label: 'Advisor', role: 'Decides & delivers', color: '#c084fc' },
}

const blank = () => ({ events: [], status: {}, metrics: {}, shots: [], plan: null, stats: null, running: false })

export function RunProvider({ children }) {
  const [runId, setRunId] = useState(null)
  const [state, setState] = useState(blank)
  const [version, setVersion] = useState(0) // bumps when a run finishes so pages refetch
  const [replaying, setReplaying] = useState(false)
  const wsRef = useRef(null)
  const replayRef = useRef(null)

  const apply = useCallback((ev) => {
    setState((s) => {
      const n = { ...s, events: s.events.length > 600 ? [...s.events.slice(-500), ev] : [...s.events, ev] }
      if (ev.type === 'run_start') return { ...blank(), running: true, events: [ev] }
      if (ev.type === 'start') n.status = { ...s.status, [ev.agent]: 'running' }
      if (ev.type === 'done') n.status = { ...s.status, [ev.agent]: 'done' }
      if (ev.type === 'error' && ev.agent !== 'system') n.status = { ...s.status, [ev.agent]: 'error' }
      if (ev.type === 'metric') n.metrics = { ...s.metrics, ...ev.data }
      if (ev.type === 'plan') n.plan = ev.data
      if (ev.type === 'screenshot') n.shots = [...s.shots.slice(-7), ev]
      if (ev.type === 'run_end') { n.running = false; n.stats = ev.data }
      return n
    })
    if (ev.type === 'run_end') setVersion((v) => v + 1)
  }, [])

  const attach = useCallback((id) => {
    wsRef.current?.close()
    setRunId(id)
    setState({ ...blank(), running: true })
    const ws = new WebSocket(wsUrl(`/ws/run/${id}`))
    ws.onmessage = (m) => apply(JSON.parse(m.data))
    wsRef.current = ws
  }, [apply])

  const start = useCallback(async (sendEmail = false) => {
    stopReplay()
    const { run_id } = await post('/api/run', { send_email: sendEmail })
    attach(run_id)
    return run_id
  }, [attach])

  const stopReplay = () => {
    if (replayRef.current) clearTimeout(replayRef.current)
    replayRef.current = null
    setReplaying(false)
  }

  /** Re-play a recorded run with its original timing (compressed) — demo safety net if Wi-Fi fails. */
  const replay = useCallback(async (id, speed = 6) => {
    stopReplay()
    wsRef.current?.close()
    const evs = await get(`/api/runs/${id}/events`)
    if (!evs.length) return
    setRunId(id)
    setState({ ...blank(), running: true })
    setReplaying(true)
    let i = 0
    const t0 = evs[0].ts
    const step = () => {
      if (i >= evs.length) { setReplaying(false); return }
      apply(evs[i])
      const gap = i + 1 < evs.length ? Math.min(1500, ((evs[i + 1].ts - evs[i].ts) * 1000) / speed) : 0
      i++
      replayRef.current = setTimeout(step, Math.max(25, gap))
    }
    step()
  }, [apply])

  useEffect(() => {
    get('/api/status').then((s) => {
      if (s.running && s.current_run) attach(s.current_run)
      else if (s.last_run) setRunId(s.last_run.id)
    }).catch(() => {})
    return () => wsRef.current?.close()
  }, [attach])

  return (
    <Ctx.Provider value={{ runId, ...state, start, replay, replaying, stopReplay, version }}>
      {children}
    </Ctx.Provider>
  )
}
