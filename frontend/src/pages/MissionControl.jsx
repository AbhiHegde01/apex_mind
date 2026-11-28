import { useEffect, useMemo, useRef, useState } from 'react'
import { ReactFlow, Background, Handle, Position } from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { Brain, CheckCircle2, Globe, History, Loader2, PlayCircle, Radio, TriangleAlert } from 'lucide-react'
import { AGENT_META, useRun } from '../RunContext'
import { get } from '../api'
import { Card, SectionTitle } from '../components/ui'

const POS = {
  orchestrator: [0, 150], scout: [210, 150], distiller: [420, 150], verifier: [630, 150], chronicle: [840, 150],
  commute: [1070, 10], wealth: [1070, 150], techradar: [1070, 290], advisor: [1300, 150],
}
const EDGES = [
  ['orchestrator', 'scout'], ['scout', 'distiller'], ['distiller', 'verifier'], ['verifier', 'chronicle'],
  ['chronicle', 'commute'], ['chronicle', 'wealth'], ['chronicle', 'techradar'],
  ['commute', 'advisor'], ['wealth', 'advisor'], ['techradar', 'advisor'],
]

function AgentNode({ data }) {
  const m = AGENT_META[data.id]
  const st = data.status
  const ring = st === 'running' ? 'pulse-ring' : ''
  return (
    <div
      className={`glass rounded-2xl px-3.5 py-2.5 w-[180px] transition-all ${ring}`}
      style={{ borderColor: st ? m.color : 'rgba(71,85,145,.35)', boxShadow: st === 'running' ? `0 0 28px ${m.color}55` : undefined, opacity: data.skipped ? 0.35 : 1 }}
    >
      <Handle type="target" position={Position.Left} style={{ background: m.color, border: 0, width: 6, height: 6 }} />
      <div className="flex items-center justify-between">
        <span className="font-bold text-white text-sm">{m.label}</span>
        {st === 'running' && <Loader2 size={14} className="animate-spin" style={{ color: m.color }} />}
        {st === 'done' && <CheckCircle2 size={14} className="text-emerald-400" />}
        {st === 'error' && <TriangleAlert size={14} className="text-rose-400" />}
      </div>
      <div className="text-[10.5px] text-slate-400">{m.role}</div>
      <div className="text-[10.5px] mt-1 truncate font-mono" style={{ color: m.color }}>{data.last || (data.skipped ? 'not needed today' : 'idle')}</div>
      <Handle type="source" position={Position.Right} style={{ background: m.color, border: 0, width: 6, height: 6 }} />
    </div>
  )
}
const nodeTypes = { agent: AgentNode }

const COUNTERS = [
  ['headlines', 'Headlines scanned'], ['articles_read', 'Articles read'], ['duplicates_removed', 'Duplicates removed'],
  ['unique_stories', 'Unique stories'], ['verified', 'Verified'], ['flagged_fake', 'Flagged fake'],
  ['threads_updated', 'Storylines'], ['forecasts', 'Forecasts'], ['decisions', 'Decisions'],
]

export default function MissionControl() {
  const { events, status, metrics, shots, plan, running, runId, replay, replaying, stats, version } = useRun()
  const [runs, setRuns] = useState([])
  const [shotIdx, setShotIdx] = useState(-1)
  const feedRef = useRef(null)

  useEffect(() => { get('/api/runs').then(setRuns).catch(() => {}) }, [version, running])
  useEffect(() => { feedRef.current?.scrollTo({ top: feedRef.current.scrollHeight, behavior: 'smooth' }) }, [events.length])
  useEffect(() => { setShotIdx(-1) }, [shots.length])

  const lastByAgent = useMemo(() => {
    const o = {}
    for (const e of events) if (['log', 'thought', 'done', 'url', 'start'].includes(e.type) && e.message) o[e.agent] = e.message
    return o
  }, [events])

  const planned = plan?.steps
  const nodes = useMemo(() => Object.entries(POS).map(([id, [x, y]]) => ({
    id, type: 'agent', position: { x, y }, draggable: false,
    data: { id, status: status[id], last: lastByAgent[id], skipped: planned && !planned.includes(id) && id !== 'orchestrator' },
  })), [status, lastByAgent, planned])

  const edges = useMemo(() => EDGES.map(([s, t]) => {
    const active = status[s] === 'done' && status[t] === 'running'
    const done = status[s] === 'done' && (status[t] === 'done' || status[t] === 'running')
    return {
      id: `${s}-${t}`, source: s, target: t, animated: active || (running && status[s] === 'running'),
      style: { stroke: done ? AGENT_META[t].color : '#263266', strokeWidth: active ? 2.5 : 1.5 },
    }
  }), [status, running])

  const urls = events.filter((e) => e.type === 'url').slice(-60)
  const feed = events.filter((e) => ['log', 'thought', 'start', 'done', 'error', 'run_end', 'plan'].includes(e.type)).slice(-200)
  const shot = shots.length ? shots[shotIdx < 0 ? shots.length - 1 : shotIdx] : null

  return (
    <div className="p-4 md:p-8 space-y-5 max-w-[1600px] mx-auto">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl md:text-3xl font-extrabold text-white tracking-tight">Mission Control</h1>
          <p className="text-slate-400 text-sm">Nine agents working together: each one collects, checks, remembers, forecasts or decides, and you can watch every step here.</p>
        </div>
        {stats && !running && <div className="text-xs text-emerald-300 flex items-center gap-2"><CheckCircle2 size={14} /> Completed in {stats.duration_s}s · {stats.llm_calls ?? 0} LLM calls ({stats.llm_cache_hits ?? 0} cached)</div>}
      </div>

      <div className="grid grid-cols-3 sm:grid-cols-5 lg:grid-cols-9 gap-2">
        {COUNTERS.map(([k, label]) => (
          <Card key={k} className="px-3 py-2.5">
            <div className="text-[9.5px] uppercase tracking-widest text-slate-400 leading-tight">{label}</div>
            <div className={`text-xl font-bold tabular-nums ${k === 'flagged_fake' ? 'text-rose-300' : k === 'decisions' ? 'text-violet-300' : 'text-white'}`}>{metrics[k] ?? (k === 'decisions' && stats ? stats.decisions : '—')}</div>
          </Card>
        ))}
      </div>

      <Card className="h-[400px] overflow-hidden relative">
        <div className="absolute top-3 left-4 z-10 text-[11px] uppercase tracking-[0.2em] text-cyan-300 font-bold flex items-center gap-2"><Brain size={14} /> Agent graph (LangGraph)</div>
        <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} fitView fitViewOptions={{ padding: 0.12 }} proOptions={{ hideAttribution: true }}
          nodesConnectable={false} elementsSelectable={false} panOnDrag zoomOnScroll={false} minZoom={0.3}>
          <Background color="#1a2347" gap={22} />
        </ReactFlow>
      </Card>

      <div className="grid lg:grid-cols-5 gap-5">
        <Card className="lg:col-span-2 p-4 flex flex-col">
          <SectionTitle icon={Radio}>Agent reasoning stream</SectionTitle>
          <div ref={feedRef} className="h-[420px] overflow-y-auto scroll-thin font-mono text-[12px] space-y-1 pr-1">
            {feed.length === 0 && <div className="text-slate-500">Press <b>Run Agents</b> or replay a past run below.</div>}
            {feed.map((e, i) => {
              const m = AGENT_META[e.agent]
              return (
                <div key={i} className="fade-in flex gap-2 leading-snug">
                  <span className="text-slate-600 shrink-0">{new Date(e.ts * 1000).toLocaleTimeString('en-IN', { hour12: false })}</span>
                  <span className="shrink-0 font-semibold" style={{ color: m?.color || '#94a3b8' }}>{(m?.label || e.agent).padEnd(10).slice(0, 10)}</span>
                  <span className={e.type === 'error' ? 'text-rose-300' : e.type === 'thought' ? 'text-violet-200 italic' : e.type === 'done' ? 'text-emerald-300' : 'text-slate-300'}>
                    {e.type === 'thought' ? '💭 ' : e.type === 'done' ? '✓ ' : e.type === 'error' ? '✗ ' : ''}{e.type === 'plan' ? `Plan: ${e.data?.steps?.join(' → ')}` : e.message}
                  </span>
                </div>
              )
            })}
          </div>
        </Card>

        <Card className="lg:col-span-3 p-4">
          <SectionTitle icon={Globe} right={shots.length > 1 && (
            <div className="flex gap-1">{shots.map((_, i) => <button key={i} onClick={() => setShotIdx(i)} className={`w-2 h-2 rounded-full ${i === (shotIdx < 0 ? shots.length - 1 : shotIdx) ? 'bg-cyan-400' : 'bg-ink-600'}`} />)}</div>
          )}>Live web activity</SectionTitle>
          <div className="grid md:grid-cols-2 gap-4">
            <div className="relative rounded-xl overflow-hidden border border-ink-700 bg-ink-900 aspect-[16/10] scanline">
              {shot ? (
                <>
                  <img src={`data:image/jpeg;base64,${shot.data.image}`} className="w-full h-full object-cover object-top" />
                  <div className="absolute bottom-0 inset-x-0 bg-ink-950/85 px-2 py-1 text-[10.5px] font-mono text-cyan-200 truncate">{shot.data.url}</div>
                </>
              ) : (
                <div className="absolute inset-0 grid place-items-center text-slate-500 text-xs text-center px-6">The Scout's headless browser streams screenshots of the pages it opens here</div>
              )}
            </div>
            <div className="h-[260px] md:h-auto md:max-h-[380px] overflow-y-auto scroll-thin space-y-1 text-[11.5px] font-mono">
              {urls.length === 0 && <div className="text-slate-500">URLs being opened will appear here.</div>}
              {urls.slice().reverse().map((e, i) => (
                <a key={i} href={e.data?.url} target="_blank" rel="noreferrer" className="flex gap-2 items-start hover:bg-ink-800 rounded px-1 py-0.5 fade-in">
                  <span className={`shrink-0 px-1 rounded text-[9.5px] uppercase ${{ read: 'bg-emerald-500/20 text-emerald-300', feed: 'bg-cyan-500/20 text-cyan-300', search: 'bg-violet-500/20 text-violet-300', api: 'bg-blue-500/20 text-blue-300', failed: 'bg-rose-500/20 text-rose-300', skipped: 'bg-slate-500/20 text-slate-400', factcheck: 'bg-pink-500/20 text-pink-300' }[e.data?.status] || 'bg-slate-500/20 text-slate-300'}`}>{e.data?.status}</span>
                  <span className="text-slate-300 break-all line-clamp-2">{e.message}</span>
                </a>
              ))}
            </div>
          </div>
          {plan?.specialists?.length > 0 && (
            <div className="mt-4 grid sm:grid-cols-3 gap-2">
              {plan.specialists.map((p) => (
                <div key={p.agent} className="rounded-xl border border-ink-700 p-2.5">
                  <div className="text-[11px] font-bold" style={{ color: AGENT_META[p.agent]?.color }}>{AGENT_META[p.agent]?.label}</div>
                  <div className="text-[11px] text-slate-400">{p.why}</div>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

      <Card className="p-4">
        <SectionTitle icon={History}>Run history · replay (works offline)</SectionTitle>
        <div className="overflow-x-auto scroll-thin">
          <table className="w-full text-sm">
            <thead className="text-[11px] uppercase tracking-wider text-slate-500 text-left">
              <tr><th className="py-1.5">Started</th><th>Trigger</th><th>Status</th><th>Stories</th><th>Flagged</th><th>Decisions</th><th>Time</th><th></th></tr>
            </thead>
            <tbody>
              {runs.map((r) => (
                <tr key={r.id} className={`border-t border-ink-700/60 ${r.id === runId ? 'text-cyan-200' : 'text-slate-300'}`}>
                  <td className="py-1.5">{new Date(r.started_at * 1000).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}</td>
                  <td>{r.trigger}{r.send_email ? ' · 📧' : ''}</td>
                  <td>{r.status}</td>
                  <td>{r.stats?.stories ?? '—'}</td>
                  <td>{r.stats?.flagged ?? '—'}</td>
                  <td>{r.stats?.decisions ?? '—'}</td>
                  <td>{r.stats?.duration_s ? `${r.stats.duration_s}s` : '—'}</td>
                  <td className="text-right">
                    <button disabled={running && !replaying} onClick={() => replay(r.id)} className="inline-flex items-center gap-1 text-cyan-300 hover:text-cyan-100 disabled:opacity-40 text-xs"><PlayCircle size={14} /> Replay</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  )
}
