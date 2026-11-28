import { useEffect, useState } from 'react'
import { NavLink, Route, Routes } from 'react-router-dom'
import { Activity, Bot, BrainCircuit, Cpu, GitBranch, Loader2, Mail, Newspaper, Play, ShieldCheck, User, Wallet } from 'lucide-react'
import { get } from './api'
import { useRun } from './RunContext'
import MissionControl from './pages/MissionControl'
import Today from './pages/Today'
import Portfolio from './pages/Portfolio'
import Threads from './pages/Threads'
import FactCheck from './pages/FactCheck'
import TechRadar from './pages/TechRadar'
import Chat from './pages/Chat'
import Profile from './pages/Profile'

const NAV = [
  { to: '/', label: 'Today', icon: Newspaper },
  { to: '/mission', label: 'Mission Control', icon: Activity },
  { to: '/portfolio', label: 'Portfolio', icon: Wallet },
  { to: '/threads', label: 'Event Threads', icon: GitBranch },
  { to: '/factcheck', label: 'Fact Check', icon: ShieldCheck },
  { to: '/tech', label: 'Tech Radar', icon: Cpu },
  { to: '/chat', label: 'Ask Apex', icon: Bot },
  { to: '/profile', label: 'My Context', icon: User },
]

export default function App() {
  const { start, running, replaying, version } = useRun()
  const [status, setStatus] = useState(null)
  const [email, setEmail] = useState(false)

  useEffect(() => { get('/api/status').then(setStatus).catch(() => {}) }, [version, running])

  return (
    <div className="h-full flex">
      <aside className="hidden md:flex w-60 shrink-0 flex-col border-r border-ink-700/60 bg-ink-950/60 backdrop-blur">
        <div className="px-5 pt-6 pb-5">
          <div className="flex items-center gap-2">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-cyan-400 to-violet-500 grid place-items-center glow-cyan">
              <BrainCircuit size={20} className="text-ink-950" />
            </div>
            <div>
              <div className="font-extrabold tracking-tight text-white leading-none">APEX MIND</div>
              <div className="text-[10px] text-slate-400 tracking-widest mt-1">DECISION INTELLIGENCE</div>
            </div>
          </div>
        </div>
        <nav className="flex-1 px-3 space-y-0.5">
          {NAV.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === '/'}
              className={({ isActive }) =>
                `flex items-center gap-3 px-3 py-2 rounded-xl text-sm transition ${isActive ? 'bg-cyan-400/10 text-cyan-200 border border-cyan-400/30' : 'text-slate-400 hover:text-white hover:bg-ink-800 border border-transparent'}`
              }
            >
              <Icon size={17} /> {label}
            </NavLink>
          ))}
        </nav>
        <div className="p-4 text-[11px] text-slate-500 space-y-1 border-t border-ink-700/60">
          <KeyDot ok={status?.keys?.llm} label={status?.keys?.llm ? `LLM: ${[status.keys.gemini && 'Gemini', status.keys.groq && 'Groq'].filter(Boolean).join(' + ')}` : 'LLM: rule-based'} />
          <KeyDot ok={status?.keys?.email} label="Email delivery" />
          <KeyDot ok={status?.keys?.tomtom} label="Live traffic" />
          <KeyDot ok={status?.keys?.factcheck} label="Fact-check DB" />
          {status?.next_scheduled && <div className="pt-1">Next brief: {new Date(status.next_scheduled).toLocaleString('en-IN', { weekday: 'short', hour: '2-digit', minute: '2-digit' })}</div>}
        </div>
      </aside>

      <main className="flex-1 min-w-0 flex flex-col">
        <header className="h-16 shrink-0 flex items-center justify-between gap-3 px-4 md:px-8 border-b border-ink-700/60 bg-ink-950/40 backdrop-blur">
          <div className="md:hidden flex gap-1 overflow-x-auto scroll-thin">
            {NAV.map(({ to, icon: Icon }) => (
              <NavLink key={to} to={to} end={to === '/'} className={({ isActive }) => `p-2 rounded-lg ${isActive ? 'text-cyan-300 bg-cyan-400/10' : 'text-slate-400'}`}><Icon size={18} /></NavLink>
            ))}
          </div>
          <div className="hidden md:block text-sm text-slate-400">
            {running ? (
              <span className="flex items-center gap-2 text-cyan-300"><span className="w-2 h-2 rounded-full bg-cyan-400 pulse-ring" /> {replaying ? 'Replaying recorded run…' : 'Agents are working…'}</span>
            ) : status?.last_run ? (
              <span>Last run {new Date(status.last_run.started_at * 1000).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })} · {status.last_run.stats?.decisions ?? 0} decisions · {status.last_run.stats?.duration_s ?? '—'}s</span>
            ) : <span>No runs yet — press Run Agents</span>}
          </div>
          <div className="flex items-center gap-3">
            <label className="hidden sm:flex items-center gap-1.5 text-xs text-slate-400 cursor-pointer select-none">
              <input type="checkbox" checked={email} onChange={(e) => setEmail(e.target.checked)} className="accent-cyan-400" />
              <Mail size={14} /> Email brief
            </label>
            <NavLink to="/mission">
              <button
                onClick={() => !running && start(email)}
                disabled={running}
                className="flex items-center gap-2 px-4 py-2 rounded-xl font-semibold text-sm bg-gradient-to-r from-cyan-400 to-violet-500 text-ink-950 hover:brightness-110 disabled:opacity-60 glow-cyan"
              >
                {running ? <Loader2 size={16} className="animate-spin" /> : <Play size={16} />} {running ? 'Running' : 'Run Agents'}
              </button>
            </NavLink>
          </div>
        </header>
        <div className="flex-1 overflow-y-auto scroll-thin">
          <Routes>
            <Route path="/" element={<Today />} />
            <Route path="/mission" element={<MissionControl />} />
            <Route path="/portfolio" element={<Portfolio />} />
            <Route path="/threads" element={<Threads />} />
            <Route path="/factcheck" element={<FactCheck />} />
            <Route path="/tech" element={<TechRadar />} />
            <Route path="/chat" element={<Chat />} />
            <Route path="/profile" element={<Profile />} />
          </Routes>
        </div>
      </main>
    </div>
  )
}

function KeyDot({ ok, label }) {
  return <div className="flex items-center gap-2"><span className={`w-1.5 h-1.5 rounded-full ${ok ? 'bg-emerald-400' : 'bg-slate-600'}`} />{label}</div>
}
