import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ChevronDown, CloudRain, Cpu, ExternalLink, GitBranch, Gauge, Newspaper, ShieldAlert, Sparkles, TrendingDown, TrendingUp, Zap } from 'lucide-react'
import { get, timeAgo } from '../api'
import { useRun } from '../RunContext'
import { ActionCard, Card, CredBadge, Empty, SectionTitle, Spark } from '../components/ui'

const CAT_COLOR = { Bengaluru: '#34d399', India: '#fb923c', World: '#60a5fa', Markets: '#10b981', Tech: '#22d3ee', Science: '#a78bfa', Sports: '#f472b6', Weather: '#38bdf8', Entertainment: '#fbbf24', Other: '#94a3b8' }

export default function Today() {
  const { version } = useRun()
  const [b, setB] = useState(null)
  const [cat, setCat] = useState('All')
  useEffect(() => { get('/api/brief/latest').then(setB).catch(() => setB({})) }, [version])

  if (!b) return <div className="p-8 text-slate-400">Loading…</div>
  if (!b.cards) return <div className="p-8"><Empty title="Your first brief is one click away" hint="Press Run Agents. Scout, Distiller, Verifier, Chronicle, Commute, Wealth, Tech Radar and Advisor will build today's brief in 1–3 minutes." /></div>

  const sections = cat === 'All' ? b.sections : b.sections.filter((s) => s.category === cat)
  const w = b.weather || {}
  return (
    <div className="p-4 md:p-8 max-w-[1500px] mx-auto space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <div className="text-xs text-slate-400">{new Date(b.generated_at * 1000).toLocaleString('en-IN', { weekday: 'long', day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' })}</div>
          <h1 className="text-2xl md:text-3xl font-extrabold text-white tracking-tight">Good {greeting()}, {b.user || 'there'}</h1>
        </div>
        <div className="flex gap-2 text-xs text-slate-400 flex-wrap">
          <Pill>{b.stats?.headlines} headlines</Pill><Pill>{b.stats?.outlets} outlets</Pill>
          <Pill>{b.stats?.stories} unique stories</Pill><Pill className="text-rose-300">{b.stats?.flagged} filtered as fake</Pill>
          <Pill className="text-violet-300">{b.stats?.decisions} decisions</Pill>
        </div>
      </div>

      <div className="grid lg:grid-cols-3 gap-5">
        <Card className="lg:col-span-2 p-5 glow-violet relative overflow-hidden">
          <div className="absolute -right-10 -top-10 w-48 h-48 rounded-full bg-violet-500/10 blur-2xl" />
          <SectionTitle icon={Sparkles} color="text-violet-300">Today in 30 seconds</SectionTitle>
          <p className="text-[15.5px] leading-relaxed text-slate-100 relative">{b.headline}</p>
        </Card>
        <Card className="p-5">
          <SectionTitle icon={CloudRain}>Weather · {w.date || 'today'}</SectionTitle>
          {w.t_max != null ? (
            <div className="flex items-end gap-5">
              <div>
                <div className="text-4xl font-bold text-white">{Math.round(w.t_max)}°<span className="text-slate-500 text-xl">/{Math.round(w.t_min)}°</span></div>
                <div className="text-sm text-slate-300 capitalize">{w.condition}</div>
              </div>
              <div className="text-sm space-y-1">
                <div className="text-cyan-300">Rain {w.rain_prob}% · {w.rain_mm} mm</div>
                {w.aqi != null && <div className={w.aqi > 150 ? 'text-rose-300' : w.aqi > 100 ? 'text-amber-300' : 'text-emerald-300'}>AQI {w.aqi}</div>}
              </div>
            </div>
          ) : <div className="text-sm text-slate-500">No weather data</div>}
          <div className="mt-4 grid grid-cols-3 gap-2">
            {Object.entries(b.markets || {}).slice(0, 3).map(([t, m]) => (
              <div key={t} className="rounded-lg border border-ink-700 p-2">
                <div className="text-[10px] text-slate-400 truncate">{m.name}</div>
                <div className="text-sm font-semibold text-white tabular-nums">{m.price?.toLocaleString('en-IN')}</div>
                <div className={`text-[11px] flex items-center gap-0.5 ${m.change_pct >= 0 ? 'text-emerald-300' : 'text-rose-300'}`}>{m.change_pct >= 0 ? <TrendingUp size={11} /> : <TrendingDown size={11} />}{m.change_pct}%</div>
              </div>
            ))}
          </div>
        </Card>
      </div>

      <div>
        <SectionTitle icon={Zap} color="text-amber-300" right={<span className="text-[11px] text-slate-500">{b.rejected?.length || 0} weak proposals rejected by self-critique</span>}>Decisions for you</SectionTitle>
        <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-4">
          {b.cards.map((c) => <ActionCard key={c.id} c={c} />)}
        </div>
      </div>

      {b.developing?.length > 0 && (
        <div>
          <SectionTitle icon={GitBranch} color="text-amber-300" right={<Link to="/threads" className="text-xs text-cyan-300">All storylines →</Link>}>Developing stories · what may happen next</SectionTitle>
          <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-4">
            {b.developing.map((d) => (
              <Card key={d.thread_id} className="p-4">
                <div className="font-semibold text-white">{d.title}</div>
                {d.cause_effect && <div className="text-[12.5px] text-amber-300 mt-1 font-mono">{d.cause_effect}</div>}
                <div className="mt-2 text-sm text-slate-300">{d.top?.scenario}</div>
                <div className="mt-2 flex items-center gap-2">
                  <div className="h-1.5 flex-1 bg-ink-700 rounded-full overflow-hidden"><div className="h-full bg-amber-400" style={{ width: `${(d.top?.likelihood || 0) * 100}%` }} /></div>
                  <span className="text-xs text-amber-200 tabular-nums">{Math.round((d.top?.likelihood || 0) * 100)}% · {d.top?.horizon}</span>
                </div>
              </Card>
            ))}
          </div>
        </div>
      )}

      <div>
        <SectionTitle icon={Newspaper}>Structured brief</SectionTitle>
        <div className="flex gap-1.5 flex-wrap mb-4">
          {['All', ...b.sections.map((s) => s.category)].map((c) => (
            <button key={c} onClick={() => setCat(c)} className={`px-3 py-1 rounded-full text-xs border ${cat === c ? 'border-cyan-400/60 text-cyan-200 bg-cyan-400/10' : 'border-ink-700 text-slate-400 hover:text-white'}`}>{c}</button>
          ))}
        </div>
        <div className="grid lg:grid-cols-2 gap-5">
          {sections.map((sec) => (
            <Card key={sec.category} className="p-4">
              <div className="text-xs font-bold tracking-[0.18em] uppercase mb-2" style={{ color: CAT_COLOR[sec.category] }}>{sec.category}</div>
              <div className="divide-y divide-ink-700/70">{sec.stories.map((s) => <StoryRow key={s.id} s={s} />)}</div>
            </Card>
          ))}
        </div>
      </div>

      {(b.tech_digest || b.skills_to_learn?.length > 0) && (
        <Card className="p-5">
          <SectionTitle icon={Cpu} right={<Link to="/tech" className="text-xs text-cyan-300">Tech Radar →</Link>}>This week in software & AI</SectionTitle>
          {b.tech_digest && <p className="text-sm text-slate-300">{b.tech_digest}</p>}
          <div className="flex flex-wrap gap-2 mt-3">
            {b.skills_to_learn?.map((s, i) => <span key={i} className="text-xs px-2 py-1 rounded-lg bg-cyan-400/10 text-cyan-200 border border-cyan-400/30" title={s.why}>Learn: {s.skill}</span>)}
          </div>
        </Card>
      )}

      {b.flagged?.length > 0 && (
        <Card className="p-5 border-rose-500/30">
          <SectionTitle icon={ShieldAlert} color="text-rose-300" right={<Link to="/factcheck" className="text-xs text-cyan-300">Fact Check →</Link>}>Filtered out: likely false or misleading</SectionTitle>
          <div className="space-y-2">
            {b.flagged.slice(0, 5).map((s) => (
              <div key={s.id} className="flex items-start justify-between gap-3 text-sm">
                <div><div className="text-rose-100 line-through decoration-rose-500/60">{s.title}</div><div className="text-[11.5px] text-slate-500">{s.cred_reasons?.slice(-2).join(' · ')}</div></div>
                <CredBadge score={s.credibility} label={s.cred_label} />
              </div>
            ))}
          </div>
        </Card>
      )}
      <div className="text-[11px] text-slate-500 flex items-center gap-2"><Gauge size={12} /> {b.disclaimer} · Reasoning: {b.stats?.llm || 'rule-based'} · {b.stats?.llm_calls} LLM calls</div>
    </div>
  )
}

function StoryRow({ s }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="py-2.5">
      <div className="flex items-start justify-between gap-3">
        <button onClick={() => setOpen(!open)} className="text-left">
          <div className="text-[14px] font-semibold text-slate-100 leading-snug hover:text-white">{s.title}</div>
        </button>
        <CredBadge score={s.credibility} label={s.cred_label} />
      </div>
      <div className="text-[13px] text-slate-400 mt-1">{s.tldr}</div>
      {s.why_it_matters && <div className="text-[12.5px] text-violet-300 mt-1">→ {s.why_it_matters}</div>}
      <div className="flex items-center gap-3 mt-1 text-[11px] text-slate-500">
        <span>{s.outlets?.slice(0, 3).join(', ')}{s.source_count > 3 ? ` +${s.source_count - 3}` : ''}</span>
        <span>{timeAgo(s.published)}</span>
        <button onClick={() => setOpen(!open)} className="flex items-center gap-0.5 hover:text-cyan-300"><ChevronDown size={12} className={open ? 'rotate-180' : ''} />details</button>
        <a href={s.url} target="_blank" rel="noreferrer" className="flex items-center gap-0.5 hover:text-cyan-300"><ExternalLink size={11} />source</a>
      </div>
      {open && (
        <div className="mt-2 pl-3 border-l border-ink-600 space-y-1 fade-in">
          {s.key_points?.map((k, i) => <div key={i} className="text-[12.5px] text-slate-300">• {k}</div>)}
          <div className="text-[11.5px] text-slate-500">Credibility: {s.cred_reasons?.join(' · ')}</div>
          {s.articles?.length > 1 && <div className="text-[11.5px] text-slate-500">Also covered by: {s.articles.slice(1).map((a, i) => <a key={i} href={a.url} target="_blank" rel="noreferrer" className="text-cyan-400 hover:underline mr-2">{a.outlet}</a>)}</div>}
        </div>
      )}
    </div>
  )
}

const Pill = ({ children, className = '' }) => <span className={`px-2.5 py-1 rounded-full border border-ink-700 bg-ink-900/60 ${className}`}>{children}</span>
const greeting = () => { const h = new Date().getHours(); return h < 12 ? 'morning' : h < 17 ? 'afternoon' : 'evening' }
