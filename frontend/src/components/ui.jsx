import { useState } from 'react'
import { ChevronDown, ExternalLink } from 'lucide-react'

export const ACTION_STYLE = {
  SWITCH: 'rose', EXIT: 'rose', REVIEW: 'rose', PATCH: 'rose', AVOID: 'rose',
  TRIM: 'amber', CAUTION: 'amber', PREPARE: 'amber', WAIT: 'amber',
  ADD: 'emerald', APPLY: 'emerald', ADOPT: 'emerald', GO: 'emerald', 'HOLD+': 'emerald',
  TRY: 'cyan', PLAN: 'cyan', HOLD: 'slate', WATCH: 'violet', IGNORE: 'slate',
}
const TONE = {
  rose: { text: 'text-rose-300', bg: 'bg-rose-500/15', border: 'border-rose-500/50', bar: 'bg-rose-500', hex: '#f43f5e' },
  amber: { text: 'text-amber-300', bg: 'bg-amber-500/15', border: 'border-amber-500/50', bar: 'bg-amber-500', hex: '#f59e0b' },
  emerald: { text: 'text-emerald-300', bg: 'bg-emerald-500/15', border: 'border-emerald-500/50', bar: 'bg-emerald-500', hex: '#10b981' },
  cyan: { text: 'text-cyan-300', bg: 'bg-cyan-500/15', border: 'border-cyan-500/50', bar: 'bg-cyan-500', hex: '#22d3ee' },
  violet: { text: 'text-violet-300', bg: 'bg-violet-500/15', border: 'border-violet-500/50', bar: 'bg-violet-500', hex: '#a78bfa' },
  slate: { text: 'text-slate-300', bg: 'bg-slate-500/15', border: 'border-slate-500/40', bar: 'bg-slate-400', hex: '#94a3b8' },
}
export const tone = (action) => TONE[ACTION_STYLE[action] || 'slate']

export function Card({ className = '', children, ...p }) {
  return <div className={`glass rounded-2xl ${className}`} {...p}>{children}</div>
}

export function SectionTitle({ icon: Icon, children, right, color = 'text-cyan-300' }) {
  return (
    <div className="flex items-center justify-between mb-3">
      <h2 className={`flex items-center gap-2 text-xs font-bold tracking-[0.18em] uppercase ${color}`}>
        {Icon && <Icon size={15} />} {children}
      </h2>
      {right}
    </div>
  )
}

export function Chip({ action, className = '' }) {
  const t = tone(action)
  return <span className={`inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-bold tracking-wide border ${t.text} ${t.bg} ${t.border} ${className}`}>{action}</span>
}

export function CredBadge({ score, label }) {
  const c = score >= 75 ? 'emerald' : score >= 55 ? 'cyan' : score >= 40 ? 'amber' : 'rose'
  const t = TONE[c]
  return (
    <span className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10.5px] font-semibold border ${t.text} ${t.bg} ${t.border}`} title={label}>
      <span className={`w-1.5 h-1.5 rounded-full ${t.bar}`} /> {label || ''} {score}
    </span>
  )
}

export function ConfidenceBar({ value, action }) {
  const t = tone(action)
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 w-20 bg-ink-700 rounded-full overflow-hidden">
        <div className={`h-full ${t.bar}`} style={{ width: `${Math.round((value || 0) * 100)}%` }} />
      </div>
      <span className="text-[11px] text-slate-400 tabular-nums">{Math.round((value || 0) * 100)}%</span>
    </div>
  )
}

const TYPE_LABEL = { commute: 'Commute', portfolio: 'Portfolio', opportunity: 'Opportunity', life: 'Life & household', tech: 'Tech', alert: 'Alert' }

export function ActionCard({ c, compact = false }) {
  const [open, setOpen] = useState(false)
  const t = tone(c.action)
  return (
    <div className={`glass rounded-2xl border-l-4 p-4 fade-in`} style={{ borderLeftColor: t.hex }}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2 mb-1">
            <Chip action={c.action} />
            <span className="text-[10.5px] uppercase tracking-widest text-slate-400">{TYPE_LABEL[c.type] || c.type} · {c.agent}</span>
          </div>
          <div className="font-semibold text-white leading-snug">{c.title}</div>
          {c.summary && <div className="text-sm text-slate-300 mt-1">{c.summary}</div>}
        </div>
        <ConfidenceBar value={c.confidence} action={c.action} />
      </div>
      {!compact && (
        <>
          {c.reasons?.length > 0 && (
            <ul className="mt-2 space-y-1 text-[13px] text-slate-300">
              {(open ? c.reasons : c.reasons.slice(0, 2)).filter(Boolean).map((r, i) => (
                <li key={i} className="flex gap-2"><span className={t.text}>›</span><span>{r}</span></li>
              ))}
            </ul>
          )}
          {(c.reasons?.length > 2 || c.evidence?.length) && (
            <button onClick={() => setOpen(!open)} className="mt-2 text-[12px] text-cyan-300 hover:text-cyan-200 flex items-center gap-1">
              <ChevronDown size={14} className={open ? 'rotate-180 transition' : 'transition'} /> {open ? 'Less' : `Evidence (${c.evidence?.length || 0})`}
            </button>
          )}
          {open && c.evidence?.length > 0 && (
            <div className="mt-2 space-y-1">
              {c.evidence.map((e, i) => (
                <a key={i} href={e.url} target="_blank" rel="noreferrer" className="flex items-center gap-1.5 text-[12px] text-slate-400 hover:text-cyan-300">
                  <ExternalLink size={12} /> <span className="truncate">{e.title}</span>
                </a>
              ))}
            </div>
          )}
          {c.data?.disclaimer && <div className="mt-2 text-[10.5px] text-slate-500 italic">{c.data.disclaimer}</div>}
        </>
      )}
    </div>
  )
}

export function Empty({ title = 'Nothing here yet', hint = 'Run the agents from the top bar to populate this view.' }) {
  return (
    <Card className="p-10 text-center">
      <div className="text-white font-semibold">{title}</div>
      <div className="text-sm text-slate-400 mt-1">{hint}</div>
    </Card>
  )
}

export function Spark({ data = [], color = '#22d3ee', w = 90, h = 26 }) {
  if (!data || data.length < 2) return null
  const min = Math.min(...data), max = Math.max(...data)
  const pts = data.map((v, i) => `${(i / (data.length - 1)) * w},${h - ((v - min) / (max - min || 1)) * h}`).join(' ')
  const up = data[data.length - 1] >= data[0]
  return (
    <svg width={w} height={h} className="overflow-visible">
      <polyline points={pts} fill="none" stroke={color || (up ? '#10b981' : '#f43f5e')} strokeWidth="1.6" strokeLinejoin="round" />
    </svg>
  )
}

export function Stat({ label, value, sub, color = 'text-white' }) {
  return (
    <div>
      <div className="text-[10.5px] uppercase tracking-widest text-slate-400">{label}</div>
      <div className={`text-2xl font-bold tabular-nums ${color}`}>{value}</div>
      {sub && <div className="text-[11px] text-slate-500">{sub}</div>}
    </div>
  )
}

export function Bar({ value, min = -1, max = 1, label }) {
  const pct = ((value - min) / (max - min)) * 100
  const mid = ((0 - min) / (max - min)) * 100
  const pos = value >= 0
  return (
    <div className="flex items-center gap-2 text-[11px]">
      <span className="w-20 text-slate-400">{label}</span>
      <div className="relative h-1.5 flex-1 bg-ink-700 rounded-full">
        <div className="absolute top-0 bottom-0 w-px bg-slate-500" style={{ left: `${mid}%` }} />
        <div
          className={`absolute top-0 bottom-0 rounded-full ${pos ? 'bg-emerald-400' : 'bg-rose-400'}`}
          style={{ left: `${Math.min(pct, mid)}%`, width: `${Math.abs(pct - mid)}%` }}
        />
      </div>
      <span className={`w-10 text-right tabular-nums ${pos ? 'text-emerald-300' : 'text-rose-300'}`}>{value >= 0 ? '+' : ''}{Number(value).toFixed(2)}</span>
    </div>
  )
}
