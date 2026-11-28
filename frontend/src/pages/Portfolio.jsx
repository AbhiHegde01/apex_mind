import { useEffect, useState } from 'react'
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts'
import { AlertTriangle, ChevronDown, ExternalLink, Landmark, PiggyBank, Plus, Rocket, Trash2, Wallet } from 'lucide-react'
import { del, fmtINR, get, post } from '../api'
import { useRun } from '../RunContext'
import { Bar, Card, Chip, ConfidenceBar, Empty, SectionTitle, Spark, Stat } from '../components/ui'

const PIE = ['#22d3ee', '#a78bfa', '#10b981', '#fbbf24', '#f472b6', '#60a5fa']

export default function Portfolio() {
  const { version } = useRun()
  const [w, setW] = useState(null)
  const [holdings, setHoldings] = useState([])
  const [open, setOpen] = useState(null)
  const [form, setForm] = useState({ ticker: '', qty: '', avg_price: '' })
  const [busy, setBusy] = useState(false)

  const load = () => {
    get('/api/portfolio').then(setW).catch(() => setW({}))
    get('/api/holdings').then(setHoldings).catch(() => {})
  }
  useEffect(load, [version])

  const add = async (e) => {
    e.preventDefault()
    if (!form.ticker || !form.qty) return
    setBusy(true)
    try { await post('/api/holdings', { ticker: form.ticker, qty: +form.qty, avg_price: +form.avg_price || 0 }) } finally { setBusy(false) }
    setForm({ ticker: '', qty: '', avg_price: '' })
    load()
  }

  const rows = w?.holdings || []
  const t = w?.totals || {}
  return (
    <div className="p-4 md:p-8 max-w-[1500px] mx-auto space-y-6">
      <div>
        <h1 className="text-2xl md:text-3xl font-extrabold text-white tracking-tight">Portfolio Intelligence</h1>
        <p className="text-slate-400 text-sm">Each holding gets a decision built from news sentiment, technical signals, compliance red flags and forecast impact. The rules make the call and the LLM only explains it.</p>
      </div>

      {rows.length > 0 && (
        <Card className="p-5 grid grid-cols-2 md:grid-cols-4 gap-5">
          <Stat label="Portfolio value" value={fmtINR(t.value)} />
          <Stat label="Invested" value={fmtINR(t.cost)} />
          <Stat label="P / L" value={fmtINR(t.pnl)} sub={t.pnl_pct != null ? `${t.pnl_pct}%` : ''} color={t.pnl >= 0 ? 'text-emerald-300' : 'text-rose-300'} />
          <Stat label="Need attention" value={rows.filter((r) => ['EXIT', 'REVIEW', 'TRIM'].includes(r.action)).length} sub="EXIT / REVIEW / TRIM" color="text-amber-300" />
        </Card>
      )}

      <Card className="p-4">
        <SectionTitle icon={Wallet}>Holdings monitor</SectionTitle>
        {!rows.length && <div className="text-sm text-slate-500 mb-3">No analysis yet. Add holdings below, then run the agents.</div>}
        <div className="space-y-2">
          {rows.map((r) => (
            <div key={r.ticker} className="rounded-xl border border-ink-700/80 bg-ink-900/40">
              <button onClick={() => setOpen(open === r.ticker ? null : r.ticker)} className="w-full grid grid-cols-12 items-center gap-3 px-3 py-3 text-left">
                <div className="col-span-5 md:col-span-3 min-w-0">
                  <div className="font-semibold text-white truncate">{r.name}</div>
                  <div className="text-[11px] text-slate-500">{r.ticker} · {r.sector || '—'} · {r.qty} @ {fmtINR(r.avg_price)}</div>
                </div>
                <div className="col-span-3 md:col-span-2 tabular-nums">
                  <div className="text-white">{fmtINR(r.price, 2)}</div>
                  <div className={`text-[11px] ${r.change_pct >= 0 ? 'text-emerald-300' : 'text-rose-300'}`}>{r.change_pct >= 0 ? '+' : ''}{r.change_pct}% today</div>
                </div>
                <div className="hidden md:block col-span-2"><Spark data={r.indicators?.spark} color={r.indicators?.ret_1m >= 0 ? '#10b981' : '#f43f5e'} /></div>
                <div className="hidden md:block col-span-2 tabular-nums">
                  <div className={r.pnl >= 0 ? 'text-emerald-300' : 'text-rose-300'}>{fmtINR(r.pnl)}</div>
                  <div className="text-[11px] text-slate-500">{r.pnl_pct}%</div>
                </div>
                <div className="col-span-4 md:col-span-3 flex items-center justify-end gap-3">
                  {r.compliance_flags?.length > 0 && <AlertTriangle size={15} className={r.hard_flag ? 'text-rose-400' : 'text-amber-400'} />}
                  <Chip action={r.action} />
                  <div className="hidden sm:block"><ConfidenceBar value={r.confidence} action={r.action} /></div>
                  <ChevronDown size={16} className={`text-slate-500 transition ${open === r.ticker ? 'rotate-180' : ''}`} />
                </div>
              </button>
              {open === r.ticker && (
                <div className="px-4 pb-4 grid md:grid-cols-3 gap-5 fade-in">
                  <div className="space-y-2">
                    <div className="text-[11px] uppercase tracking-widest text-slate-400">Signal breakdown</div>
                    <Bar label="News (35%)" value={r.scores.news} />
                    <Bar label="Technical (25%)" value={r.scores.technical} />
                    <Bar label="Compliance (−25%)" value={-r.scores.compliance} />
                    <Bar label="Forecast (15%)" value={r.scores.forecast} />
                    <div className="border-t border-ink-700 pt-2"><Bar label="Total" value={r.scores.total} /></div>
                    <div className="text-[11px] text-slate-500">RSI {r.indicators?.rsi14} · 50-DMA {r.indicators?.sma50} · 200-DMA {r.indicators?.sma200 ?? '—'} · {r.indicators?.drawdown_pct}% from 52w high</div>
                  </div>
                  <div className="space-y-2">
                    <div className="text-[11px] uppercase tracking-widest text-slate-400">Why {r.action}</div>
                    {r.reasons.map((x, i) => <div key={i} className="text-[13px] text-slate-200">› {x}</div>)}
                    {r.risks?.length > 0 && <div className="text-[12.5px] text-amber-200">Risks: {r.risks.join('; ')}</div>}
                    {r.what_would_change_my_mind && <div className="text-[12.5px] text-violet-300">What would change my mind: {r.what_would_change_my_mind}</div>}
                    {r.forecast_notes?.map((n, i) => <div key={i} className="text-[12px] text-amber-300">⟶ {n}</div>)}
                  </div>
                  <div className="space-y-2">
                    <div className="text-[11px] uppercase tracking-widest text-slate-400">Compliance & governance</div>
                    {r.compliance_flags?.length ? r.compliance_flags.map((f, i) => (
                      <a key={i} href={f.url} target="_blank" rel="noreferrer" className={`block text-[12.5px] rounded-lg p-2 border ${f.severity === 'high' ? 'border-rose-500/40 bg-rose-500/10 text-rose-200' : 'border-amber-500/40 bg-amber-500/10 text-amber-100'}`}>
                        <b className="uppercase text-[10.5px]">{f.severity} · {f.signal}</b><div>{f.text}</div>
                      </a>
                    )) : <div className="text-[12.5px] text-emerald-300">No SEBI / ED / auditor / pledge / surveillance signals found</div>}
                    <div className="text-[11px] uppercase tracking-widest text-slate-400 pt-2">Evidence ({r.news_count})</div>
                    {r.evidence.slice(0, 5).map((e, i) => <a key={i} href={e.url} target="_blank" rel="noreferrer" className="flex gap-1 text-[12px] text-slate-400 hover:text-cyan-300"><ExternalLink size={11} className="mt-0.5 shrink-0" /><span className="line-clamp-1">{e.title}</span></a>)}
                  </div>
                </div>
              )}
            </div>
          ))}
        </div>

        <form onSubmit={add} className="mt-4 flex flex-wrap gap-2 items-center">
          <input value={form.ticker} onChange={(e) => setForm({ ...form, ticker: e.target.value })} placeholder="Ticker (e.g. TATAPOWER)" className="inp w-48" />
          <input value={form.qty} onChange={(e) => setForm({ ...form, qty: e.target.value })} placeholder="Qty" type="number" className="inp w-24" />
          <input value={form.avg_price} onChange={(e) => setForm({ ...form, avg_price: e.target.value })} placeholder="Avg price ₹" type="number" className="inp w-32" />
          <button disabled={busy} className="flex items-center gap-1 px-3 py-2 rounded-lg bg-cyan-400/15 text-cyan-200 border border-cyan-400/40 text-sm"><Plus size={14} />{busy ? 'Adding…' : 'Add holding'}</button>
          <span className="text-[11px] text-slate-500">NSE tickers get “.NS” automatically</span>
        </form>
        {holdings.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-2">
            {holdings.map((h) => (
              <span key={h.id} className="text-[11.5px] px-2 py-1 rounded-lg border border-ink-700 text-slate-300 flex items-center gap-1.5">
                {h.ticker} × {h.qty}
                <button onClick={async () => { await del(`/api/holdings/${h.id}`); load() }} className="text-slate-500 hover:text-rose-400"><Trash2 size={12} /></button>
              </span>
            ))}
          </div>
        )}
      </Card>

      {w?.macro && (
        <div className="grid lg:grid-cols-3 gap-5">
          <Card className="p-4 lg:col-span-1">
            <SectionTitle icon={Landmark}>Markets & commodities</SectionTitle>
            <div className="space-y-2.5">
              {Object.entries(w.macro).map(([k, m]) => (
                <div key={k} className="flex items-center justify-between gap-2">
                  <div className="min-w-0"><div className="text-sm text-white">{m.name}</div><div className="text-[11px] text-slate-500">1M {m.ret_1m ?? '—'}% · 3M {m.ret_3m ?? '—'}% · RSI {m.rsi14}</div></div>
                  <Spark data={m.spark} w={70} color={m.trend === 'up' ? '#10b981' : m.trend === 'down' ? '#f43f5e' : '#94a3b8'} />
                  <div className="text-right tabular-nums"><div className="text-sm text-white">{m.price?.toLocaleString('en-IN')}</div><div className={`text-[11px] ${m.change_pct >= 0 ? 'text-emerald-300' : 'text-rose-300'}`}>{m.change_pct}%</div></div>
                </div>
              ))}
            </div>
          </Card>
          <Card className="p-4">
            <SectionTitle icon={PiggyBank}>Idle cash plan · {fmtINR(w.cash_plan?.amount)}</SectionTitle>
            <div className="h-44">
              <ResponsiveContainer>
                <PieChart>
                  <Pie data={w.cash_plan?.plan || []} dataKey="pct" nameKey="bucket" innerRadius={45} outerRadius={70} paddingAngle={2} stroke="none">
                    {(w.cash_plan?.plan || []).map((_, i) => <Cell key={i} fill={PIE[i % PIE.length]} />)}
                  </Pie>
                  <Tooltip contentStyle={{ background: '#111833', border: '1px solid #263266', borderRadius: 8, fontSize: 12 }} formatter={(v, n) => [`${v}%`, n]} />
                </PieChart>
              </ResponsiveContainer>
            </div>
            <div className="space-y-1">
              {w.cash_plan?.plan?.map((p, i) => (
                <div key={p.bucket} className="flex justify-between text-[12.5px]"><span className="flex items-center gap-2 text-slate-300"><span className="w-2 h-2 rounded-full" style={{ background: PIE[i % PIE.length] }} />{p.bucket}</span><span className="tabular-nums text-white">{p.pct}% · {fmtINR(p.amount)}</span></div>
              ))}
            </div>
            {w.cash_plan?.notes?.map((n, i) => <div key={i} className="text-[12px] text-violet-300 mt-2">› {n}</div>)}
          </Card>
          <Card className="p-4">
            <SectionTitle icon={Rocket}>IPO radar</SectionTitle>
            {w.ipos?.length ? w.ipos.map((i, k) => (
              <div key={k} className="py-2 border-b border-ink-700/70 last:border-0">
                <div className="flex items-center justify-between gap-2"><span className="text-sm text-white">{i.name}</span><Chip action={i.verdict} /></div>
                {i.reasons?.map((r, j) => <div key={j} className="text-[12px] text-slate-400">› {r}</div>)}
              </div>
            )) : <div className="text-sm text-slate-500">No open or upcoming IPOs found in today's sources.</div>}
          </Card>
        </div>
      )}
      {!rows.length && !w?.macro && <Empty />}
      <div className="text-[11px] text-slate-500">{w?.disclaimer || 'Educational decision support. This is not SEBI-registered investment advice.'}</div>
    </div>
  )
}
