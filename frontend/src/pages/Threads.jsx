import { useEffect, useState } from 'react'
import { ArrowRight, ExternalLink, GitBranch, History, Target } from 'lucide-react'
import { get } from '../api'
import { useRun } from '../RunContext'
import { Card, Empty, SectionTitle } from '../components/ui'

const AREA = { markets: '#10b981', household: '#fbbf24', commute: '#34d399', career: '#60a5fa', tech: '#22d3ee', safety: '#f43f5e' }

export default function Threads() {
  const { version } = useRun()
  const [threads, setThreads] = useState(null)
  const [sel, setSel] = useState(null)
  useEffect(() => { get('/api/threads').then((t) => { setThreads(t); setSel((s) => s || t[0]?.id) }).catch(() => setThreads([])) }, [version])

  if (!threads) return <div className="p-8 text-slate-400">Loading…</div>
  if (!threads.length) return <div className="p-8"><Empty title="No storylines yet" hint="Chronicle builds event threads from significant multi-source stories. The more days Apex Mind runs, the richer its memory and forecasts get." /></div>
  const t = threads.find((x) => x.id === sel) || threads[0]
  const f = t.forecasts?.[0]

  return (
    <div className="p-4 md:p-8 max-w-[1500px] mx-auto">
      <h1 className="text-2xl md:text-3xl font-extrabold text-white tracking-tight">Event Threads</h1>
      <p className="text-slate-400 text-sm mb-5">Chronicle keeps a memory of past events and connects today's news to it, then works out what is likely to follow and how it could affect you.</p>
      <div className="grid lg:grid-cols-12 gap-5">
        <Card className="lg:col-span-4 p-3 max-h-[75vh] overflow-y-auto scroll-thin">
          {threads.map((x) => (
            <button key={x.id} onClick={() => setSel(x.id)} className={`w-full text-left p-3 rounded-xl mb-1 border ${x.id === t.id ? 'border-amber-400/50 bg-amber-400/10' : 'border-transparent hover:bg-ink-800'}`}>
              <div className="flex items-center justify-between gap-2"><span className="font-semibold text-white text-sm">{x.title}</span><span className="text-[10.5px] text-slate-500 shrink-0">{x.events.length} events</span></div>
              <div className="text-[11.5px] text-slate-400 line-clamp-2 mt-0.5">{x.summary}</div>
              {x.forecasts?.length > 0 && <div className="text-[10.5px] text-amber-300 mt-1">{x.forecasts[0].scenarios?.length} scenarios forecast</div>}
            </button>
          ))}
        </Card>

        <div className="lg:col-span-8 space-y-5">
          <Card className="p-5">
            <div className="flex items-center gap-2 text-xs text-amber-300 font-bold tracking-widest uppercase"><GitBranch size={14} /> Storyline</div>
            <h2 className="text-xl font-bold text-white mt-1">{t.title}</h2>
            <p className="text-sm text-slate-300 mt-1">{f?.summary || t.summary}</p>
            {f?.cause_effect && (
              <div className="mt-3 flex flex-wrap items-center gap-1.5 text-[12.5px] font-mono">
                {f.cause_effect.split(/\s*(?:→|->)\s*/).map((p, i, a) => (
                  <span key={i} className="flex items-center gap-1.5"><span className="px-2 py-1 rounded-lg bg-amber-400/10 border border-amber-400/30 text-amber-100">{p}</span>{i < a.length - 1 && <ArrowRight size={14} className="text-amber-400" />}</span>
                ))}
              </div>
            )}
          </Card>

          {f?.scenarios?.length > 0 && (
            <div>
              <SectionTitle icon={Target} color="text-amber-300">Scenarios · {new Date(f.created_at * 1000).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}</SectionTitle>
              <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-4">
                {f.scenarios.map((s, i) => (
                  <Card key={i} className="p-4">
                    <div className="flex items-baseline justify-between gap-2">
                      <div className="text-3xl font-extrabold text-amber-300 tabular-nums">{Math.round((s.likelihood || 0) * 100)}%</div>
                      <div className="text-[11px] text-slate-400">{s.horizon}</div>
                    </div>
                    <div className="h-1.5 bg-ink-700 rounded-full mt-1 overflow-hidden"><div className="h-full bg-gradient-to-r from-amber-500 to-rose-500" style={{ width: `${(s.likelihood || 0) * 100}%` }} /></div>
                    <div className="text-sm text-white mt-3 font-medium">{s.scenario}</div>
                    {s.triggers?.length > 0 && <div className="text-[11.5px] text-slate-400 mt-2">Watch for: {s.triggers.join('; ')}</div>}
                    <div className="mt-2 space-y-1">
                      {s.impacts?.map((im, j) => (
                        <div key={j} className="text-[12px] flex gap-1.5"><span className="shrink-0 px-1.5 rounded text-[10px] uppercase font-bold" style={{ color: AREA[im.area] || '#94a3b8', background: (AREA[im.area] || '#94a3b8') + '22' }}>{im.area}</span><span className="text-slate-300">{im.detail} {im.direction === 'up' ? '↑' : im.direction === 'down' ? '↓' : '⚠'}</span></div>
                      ))}
                    </div>
                  </Card>
                ))}
              </div>
            </div>
          )}

          {f?.user_actions?.length > 0 && (
            <Card className="p-4">
              <SectionTitle color="text-violet-300">What you can do</SectionTitle>
              {f.user_actions.map((a, i) => <div key={i} className="text-sm text-slate-200 py-1">› <b>{a.action}</b> <span className="text-slate-400">— {a.why}</span></div>)}
            </Card>
          )}

          {f?.previous_review?.length > 0 && (
            <Card className="p-4">
              <SectionTitle icon={History} color="text-cyan-300">Self-evaluation of earlier predictions</SectionTitle>
              {f.previous_review.map((r, i) => (
                <div key={i} className="flex justify-between gap-3 text-[13px] py-1"><span className="text-slate-300">{r.scenario}</span><span className={`shrink-0 text-[11px] font-bold uppercase ${r.status === 'happened' ? 'text-emerald-300' : r.status === 'developing' ? 'text-amber-300' : 'text-slate-500'}`}>{r.status}</span></div>
              ))}
            </Card>
          )}

          <Card className="p-5">
            <SectionTitle>Timeline</SectionTitle>
            <div className="relative pl-5">
              <div className="absolute left-1.5 top-1 bottom-1 w-px bg-ink-600" />
              {t.events.map((e) => (
                <div key={e.id} className="relative mb-4">
                  <span className="absolute -left-[17px] top-1.5 w-2.5 h-2.5 rounded-full bg-amber-400 ring-4 ring-ink-900" />
                  <div className="text-[11px] text-slate-500">{new Date(e.ts * 1000).toLocaleString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })} · {e.source}</div>
                  <a href={e.url} target="_blank" rel="noreferrer" className="text-sm font-semibold text-white hover:text-cyan-300 flex gap-1">{e.title}<ExternalLink size={11} className="mt-1 shrink-0" /></a>
                  <div className="text-[12.5px] text-slate-400">{e.summary}</div>
                </div>
              ))}
            </div>
          </Card>
        </div>
      </div>
    </div>
  )
}
