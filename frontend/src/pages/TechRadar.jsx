import { useEffect, useMemo, useState } from 'react'
import { Bug, Cpu, ExternalLink, GraduationCap, Radar as RadarIcon, Sparkles } from 'lucide-react'
import { get } from '../api'
import { useRun } from '../RunContext'
import { ActionCard, Card, Chip, Empty, SectionTitle } from '../components/ui'

const RINGS = ['Adopt', 'Trial', 'Assess', 'Hold']
const RING_COLOR = { Adopt: '#10b981', Trial: '#22d3ee', Assess: '#a78bfa', Hold: '#64748b' }
const QCOLOR = ['#22d3ee', '#a78bfa', '#fbbf24', '#f472b6']

function hash(s) { let h = 0; for (const c of s) h = (h * 31 + c.charCodeAt(0)) >>> 0; return h }

function Radar({ items, quadrants, onSelect, selected }) {
  const size = 520, c = size / 2, R = c - 20
  const ringR = [0.3, 0.55, 0.78, 1].map((f) => f * R)
  const dots = items.map((it) => {
    const q = Math.max(0, quadrants.indexOf(it.quadrant))
    const r = RINGS.indexOf(it.ring)
    const h = hash(it.title)
    const a0 = (q * Math.PI) / 2 + 0.12, a1 = ((q + 1) * Math.PI) / 2 - 0.12
    const ang = a0 + ((h % 1000) / 1000) * (a1 - a0)
    const inner = r === 0 ? 18 : ringR[r - 1] + 10
    const rad = inner + (((h >> 10) % 1000) / 1000) * (ringR[r] - inner - 10)
    return { it, x: c + rad * Math.cos(ang - Math.PI), y: c + rad * Math.sin(ang - Math.PI), q }
  })
  return (
    <svg viewBox={`0 0 ${size} ${size}`} className="w-full max-w-[520px] mx-auto">
      {ringR.slice().reverse().map((r, i) => <circle key={i} cx={c} cy={c} r={r} fill={i % 2 ? '#0e1530' : '#0b1020'} stroke="#263266" />)}
      <line x1={c - R} y1={c} x2={c + R} y2={c} stroke="#263266" />
      <line x1={c} y1={c - R} x2={c} y2={c + R} stroke="#263266" />
      {RINGS.map((name, i) => <text key={name} x={c + 4} y={c - ringR[i] + 13} fill={RING_COLOR[name]} fontSize="10" fontWeight="700" letterSpacing="1">{name.toUpperCase()}</text>)}
      {quadrants.map((q, i) => {
        const pos = [[14, 22, 'start'], [size - 14, 22, 'end'], [size - 14, size - 10, 'end'], [14, size - 10, 'start']][i]
        return <text key={q} x={pos[0]} y={pos[1]} textAnchor={pos[2]} fill={QCOLOR[i]} fontSize="12" fontWeight="700">{q}</text>
      })}
      {dots.map(({ it, x, y, q }) => (
        <g key={it.url + it.title} onClick={() => onSelect(it)} className="cursor-pointer">
          <circle cx={x} cy={y} r={selected === it ? 9 : 6} fill={QCOLOR[q]} opacity={it.ring === 'Hold' ? 0.4 : 0.95} stroke={selected === it ? '#fff' : 'none'} strokeWidth="2">
            <title>{it.title}</title>
          </circle>
        </g>
      ))}
    </svg>
  )
}

export default function TechRadar() {
  const { version } = useRun()
  const [t, setT] = useState(null)
  const [sel, setSel] = useState(null)
  const [filter, setFilter] = useState('ALL')
  const [cards, setCards] = useState([])
  useEffect(() => {
    get('/api/tech').then(setT).catch(() => setT({}))
    get('/api/brief/latest').then((b) => setCards((b.cards || []).filter((c) => c.type === 'tech'))).catch(() => {})
  }, [version])
  const items = useMemo(() => (t?.items || []).filter((i) => filter === 'ALL' || i.verdict === filter), [t, filter])

  if (!t) return <div className="p-8 text-slate-400">Loading…</div>
  if (!t.items) return <div className="p-8"><Empty title="Tech Radar is empty" hint="Run the agents. Tech Radar checks GitHub, Hacker News, arXiv, Hugging Face and engineering blogs against your stack." /></div>
  const cur = sel || items[0]

  return (
    <div className="p-4 md:p-8 max-w-[1500px] mx-auto space-y-6">
      <div>
        <h1 className="text-2xl md:text-3xl font-extrabold text-white tracking-tight">Tech Radar</h1>
        <p className="text-slate-400 text-sm">Software, AI/ML and developer tools ranked by how much they matter to your stack and projects, with hype filtered out.</p>
      </div>

      {t.digest && (
        <Card className="p-5 glow-cyan"><SectionTitle icon={Sparkles}>This week in software & AI</SectionTitle><p className="text-[15px] text-slate-100 leading-relaxed">{t.digest}</p></Card>
      )}

      {cards.length > 0 && (
        <div>
          <SectionTitle icon={Cpu}>Decisions for your projects</SectionTitle>
          <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-4">{cards.map((c) => <ActionCard key={c.id} c={c} />)}</div>
        </div>
      )}

      <div className="grid lg:grid-cols-12 gap-5">
        <Card className="lg:col-span-7 p-4">
          <SectionTitle icon={RadarIcon} right={
            <div className="flex gap-1">{['ALL', 'ADOPT', 'TRY', 'WATCH', 'IGNORE'].map((f) => <button key={f} onClick={() => setFilter(f)} className={`text-[10.5px] px-2 py-0.5 rounded border ${filter === f ? 'border-cyan-400/60 text-cyan-200' : 'border-ink-700 text-slate-500'}`}>{f}</button>)}</div>
          }>Radar</SectionTitle>
          <Radar items={items} quadrants={t.quadrants} onSelect={setSel} selected={cur} />
        </Card>
        <div className="lg:col-span-5 space-y-4">
          {cur && (
            <Card className="p-5 fade-in">
              <div className="flex items-center gap-2 mb-1"><Chip action={cur.verdict} /><span className="text-[11px] text-slate-400">{cur.source} · {cur.quadrant} · {cur.maturity || ''}</span></div>
              <a href={cur.url} target="_blank" rel="noreferrer" className="text-lg font-bold text-white hover:text-cyan-300 flex gap-1.5">{cur.title}<ExternalLink size={14} className="mt-1.5" /></a>
              <div className="text-sm text-slate-300 mt-1">{cur.what_it_is || cur.text}</div>
              {cur.why && <div className="text-sm text-violet-200 mt-2">Why for you: {cur.why}</div>}
              {cur.how_to_use && <div className="text-sm text-cyan-200 mt-1">How to use: {cur.how_to_use}</div>}
              <div className="text-[11.5px] text-slate-500 mt-2">{cur.signal} · relevance {cur.relevance}{cur.hype ? ' · ⚠ hype flagged' : ''}</div>
            </Card>
          )}
          <Card className="p-4 max-h-[330px] overflow-y-auto scroll-thin">
            {items.map((i) => (
              <button key={i.url + i.title} onClick={() => setSel(i)} className={`w-full text-left flex items-center gap-2 py-1.5 px-2 rounded-lg ${cur === i ? 'bg-ink-700' : 'hover:bg-ink-800'}`}>
                <Chip action={i.verdict} className="shrink-0 w-[62px] justify-center" />
                <span className="text-[13px] text-slate-200 truncate">{i.title}</span>
                <span className="ml-auto text-[10.5px] text-slate-500 shrink-0">{i.source}</span>
              </button>
            ))}
          </Card>
        </div>
      </div>

      <div className="grid md:grid-cols-2 gap-5">
        <Card className="p-4">
          <SectionTitle icon={Bug} color="text-rose-300">Dependency security ({t.dependencies?.length || 0} checked on OSV.dev)</SectionTitle>
          {t.vulnerabilities?.length ? t.vulnerabilities.map((v) => (
            <div key={v.name} className="py-2 border-b border-ink-700/60 last:border-0">
              <div className="flex justify-between"><span className="text-sm text-white font-mono">{v.name}@{v.version}</span><span className="text-[11px] text-rose-300">{v.vuln_count} vulns · {v.ecosystem}</span></div>
              {v.vulns.slice(0, 2).map((x) => <a key={x.id} href={x.url} target="_blank" rel="noreferrer" className="block text-[12px] text-slate-400 hover:text-cyan-300">{x.id}{x.fixed_in ? ` (fixed in ${x.fixed_in})` : ''}: {x.summary}</a>)}
            </div>
          )) : <div className="text-sm text-emerald-300">No known vulnerabilities in your listed dependencies.</div>}
        </Card>
        <Card className="p-4">
          <SectionTitle icon={GraduationCap} color="text-emerald-300">Skills worth learning this month</SectionTitle>
          {t.skills_to_learn?.map((s, i) => <div key={i} className="py-1.5"><div className="text-sm text-white font-semibold">{s.skill}</div><div className="text-[12.5px] text-slate-400">{s.why}</div></div>)}
        </Card>
      </div>
    </div>
  )
}
