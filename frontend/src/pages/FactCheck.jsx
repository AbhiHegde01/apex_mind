import { useEffect, useMemo, useState } from 'react'
import { Bar, BarChart, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { ExternalLink, Loader2, ScanSearch, ShieldCheck } from 'lucide-react'
import { get, post } from '../api'
import { useRun } from '../RunContext'
import { Card, CredBadge, SectionTitle } from '../components/ui'

const SAMPLES = [
  'RBI announces ₹2000 notes will be banned from next Monday',
  'NASA confirms Earth will experience 6 days of total darkness next month',
  'Government giving free laptops to all students, register on this WhatsApp link',
]

export default function FactCheck() {
  const { version } = useRun()
  const [stories, setStories] = useState([])
  const [claim, setClaim] = useState('')
  const [res, setRes] = useState(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => { get('/api/stories?days=1').then(setStories).catch(() => {}) }, [version])

  const check = async (c) => {
    const text = (c ?? claim).trim()
    if (!text) return
    setClaim(text); setBusy(true); setRes(null)
    try { setRes(await post('/api/verify', { claim: text })) } catch (e) { setRes({ error: e.message }) } finally { setBusy(false) }
  }

  const dist = useMemo(() => {
    const b = [['0–39', 0, '#f43f5e'], ['40–54', 0, '#f59e0b'], ['55–74', 0, '#22d3ee'], ['75–100', 0, '#10b981']]
    for (const s of stories) { const c = s.credibility ?? 0; b[c < 40 ? 0 : c < 55 ? 1 : c < 75 ? 2 : 3][1]++ }
    return b.map(([name, count, color]) => ({ name, count, color }))
  }, [stories])
  const sorted = [...stories].sort((a, b) => a.credibility - b.credibility)

  return (
    <div className="p-4 md:p-8 max-w-[1400px] mx-auto space-y-6">
      <div>
        <h1 className="text-2xl md:text-3xl font-extrabold text-white tracking-tight">Fact Check</h1>
        <p className="text-slate-400 text-sm">Credibility = source reputation × independent corroboration × fact-check databases × red-flag review.</p>
      </div>

      <Card className="p-5 glow-violet">
        <SectionTitle icon={ScanSearch} color="text-pink-300">Check a claim or WhatsApp forward</SectionTitle>
        <div className="flex flex-col sm:flex-row gap-2">
          <input value={claim} onChange={(e) => setClaim(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && check()} placeholder="Paste a headline, forward or rumour…" className="inp flex-1 !py-3" />
          <button onClick={() => check()} disabled={busy} className="px-5 py-2.5 rounded-xl bg-gradient-to-r from-pink-500 to-violet-500 text-white font-semibold text-sm flex items-center gap-2 justify-center">{busy ? <Loader2 size={16} className="animate-spin" /> : <ShieldCheck size={16} />} Verify</button>
        </div>
        <div className="flex flex-wrap gap-2 mt-2">
          {SAMPLES.map((s) => <button key={s} onClick={() => check(s)} className="text-[11.5px] px-2 py-1 rounded-lg border border-ink-700 text-slate-400 hover:text-white">{s}</button>)}
        </div>
        {busy && <div className="mt-4 text-sm text-slate-400">Searching the live web for corroboration, querying fact-check databases, reviewing evidence…</div>}
        {res?.error && <div className="mt-4 text-sm text-rose-300">{res.error}</div>}
        {res && !res.error && (
          <div className="mt-5 grid md:grid-cols-3 gap-5 fade-in">
            <div className="text-center">
              <div className={`text-6xl font-extrabold tabular-nums ${res.credibility >= 75 ? 'text-emerald-300' : res.credibility >= 55 ? 'text-cyan-300' : res.credibility >= 40 ? 'text-amber-300' : 'text-rose-400'}`}>{res.credibility}</div>
              <div className="text-sm font-bold uppercase tracking-widest text-white mt-1">{res.label}</div>
            </div>
            <div className="md:col-span-2 space-y-1.5">
              {res.reasons.map((r, i) => <div key={i} className="text-sm text-slate-200">› {r}</div>)}
              {res.explanation && <div className="text-sm text-violet-200 mt-2">{res.explanation}</div>}
              {res.fact_checks?.map((f, i) => <a key={i} href={f.url} target="_blank" rel="noreferrer" className="block text-[12.5px] text-pink-200 hover:underline">🔎 {f.publisher}: “{f.rating}” — {f.claim}</a>)}
              {res.evidence?.length > 0 && <div className="text-[11px] uppercase tracking-widest text-slate-500 pt-2">Coverage found</div>}
              {res.evidence?.map((e, i) => (
                <a key={i} href={e.url} target="_blank" rel="noreferrer" className="flex items-center gap-2 text-[12.5px] text-slate-400 hover:text-cyan-300"><ExternalLink size={11} /><span className="text-slate-300">{e.publisher}</span><span className="truncate">{e.title}</span></a>
              ))}
            </div>
          </div>
        )}
      </Card>

      <div className="grid lg:grid-cols-3 gap-5">
        <Card className="p-4">
          <SectionTitle>Today's credibility distribution</SectionTitle>
          <div className="h-52">
            <ResponsiveContainer>
              <BarChart data={dist}>
                <XAxis dataKey="name" stroke="#64748b" fontSize={11} tickLine={false} axisLine={false} />
                <YAxis stroke="#64748b" fontSize={11} tickLine={false} axisLine={false} allowDecimals={false} width={28} />
                <Tooltip cursor={{ fill: '#1a2347' }} contentStyle={{ background: '#111833', border: '1px solid #263266', borderRadius: 8, fontSize: 12 }} />
                <Bar dataKey="count" radius={[6, 6, 0, 0]}>{dist.map((d, i) => <Cell key={i} fill={d.color} />)}</Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
          <div className="text-[11.5px] text-slate-500">{stories.length} stories scored in the last 24h</div>
        </Card>
        <Card className="p-4 lg:col-span-2 max-h-[440px] overflow-y-auto scroll-thin">
          <SectionTitle>Lowest-credibility stories (and why)</SectionTitle>
          {sorted.slice(0, 25).map((s) => (
            <div key={s.id} className="py-2 border-b border-ink-700/60 last:border-0">
              <div className="flex justify-between gap-3"><a href={s.url} target="_blank" rel="noreferrer" className="text-sm text-slate-100 hover:text-cyan-300">{s.title}</a><CredBadge score={s.credibility} label={s.cred_label} /></div>
              <div className="text-[11.5px] text-slate-500">{s.cred_reasons?.join(' · ')}</div>
            </div>
          ))}
        </Card>
      </div>
    </div>
  )
}
