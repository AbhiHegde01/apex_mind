import { useEffect, useRef, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import { Bot, CheckCircle2, ExternalLink, Loader2, Send, User, Wrench } from 'lucide-react'
import { streamChat } from '../api'

const SUGGEST = [
  'Should I take my bike to office today?',
  'I have ₹10 lakh idle — where should I invest it this month?',
  'Is it a good time to buy gold or silver?',
  'What could happen next in the Middle East and how does it affect me?',
  'Any red flags in my holdings?',
  'Which new AI tools should I try for my RAG project?',
]

export default function Chat() {
  const [msgs, setMsgs] = useState(() => {
    try { return JSON.parse(localStorage.getItem('apex_chat') || '[]') } catch { return [] }
  })
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const endRef = useRef(null)
  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' })
    try { localStorage.setItem('apex_chat', JSON.stringify(msgs.slice(-30))) } catch {}
  }, [msgs])

  const send = async (text) => {
    const q = (text ?? input).trim()
    if (!q || busy) return
    setInput('')
    const history = msgs.filter((m) => m.content).map((m) => ({ role: m.role, content: m.content }))
    setMsgs((m) => [...m, { role: 'user', content: q }, { role: 'assistant', content: '', steps: [], status: 'Thinking…' }])
    setBusy(true)
    const patch = (fn) => setMsgs((m) => { const c = [...m]; c[c.length - 1] = fn({ ...c[c.length - 1] }); return c })
    try {
      await streamChat({ message: q, history }, (ev) => {
        if (ev.type === 'status') patch((x) => ({ ...x, status: ev.text }))
        if (ev.type === 'tool') patch((x) => {
          const steps = [...(x.steps || [])]
          const i = steps.findIndex((s) => s.name === ev.name && s.status === 'running')
          if (ev.status === 'running') steps.push(ev); else if (i >= 0) steps[i] = { ...steps[i], ...ev }
          return { ...x, steps, status: ev.status === 'running' ? `Consulting ${ev.name}…` : 'Composing answer…' }
        })
        if (ev.type === 'answer') patch((x) => ({ ...x, content: ev.text, sources: ev.sources, status: null }))
      })
    } catch (e) {
      patch((x) => ({ ...x, content: `Error: ${e.message}`, status: null }))
    } finally { setBusy(false) }
  }

  return (
    <div className="h-full flex flex-col max-w-[1000px] mx-auto px-4 md:px-8">
      <div className="pt-6 pb-3 flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-extrabold text-white tracking-tight">Ask Apex</h1>
          <p className="text-slate-400 text-sm">Ask a question and the orchestrator picks which agents and tools to use, then answers with sources.</p>
        </div>
        {msgs.length > 0 && <button onClick={() => setMsgs([])} className="text-xs text-slate-500 hover:text-white">Clear</button>}
      </div>
      <div className="flex-1 overflow-y-auto scroll-thin space-y-5 pb-4">
        {msgs.length === 0 && (
          <div className="grid sm:grid-cols-2 gap-2 mt-6">
            {SUGGEST.map((s) => <button key={s} onClick={() => send(s)} className="glass rounded-xl p-3 text-left text-sm text-slate-300 hover:text-white hover:border-cyan-400/40">{s}</button>)}
          </div>
        )}
        {msgs.map((m, i) => (
          <div key={i} className={`flex gap-3 fade-in ${m.role === 'user' ? 'justify-end' : ''}`}>
            {m.role === 'assistant' && <div className="w-8 h-8 shrink-0 rounded-lg bg-gradient-to-br from-cyan-400 to-violet-500 grid place-items-center"><Bot size={16} className="text-ink-950" /></div>}
            <div className={`max-w-[85%] ${m.role === 'user' ? 'bg-cyan-400/10 border border-cyan-400/30 rounded-2xl rounded-tr-sm px-4 py-2.5 text-slate-100' : 'flex-1'}`}>
              {m.role === 'user' ? m.content : (
                <>
                  {m.steps?.length > 0 && (
                    <div className="flex flex-wrap gap-1.5 mb-2">
                      {m.steps.map((s, j) => (
                        <span key={j} className="inline-flex items-center gap-1 text-[11px] px-2 py-0.5 rounded-md bg-ink-800 border border-ink-600 text-slate-300" title={s.preview}>
                          {s.status === 'running' ? <Loader2 size={11} className="animate-spin text-cyan-300" /> : <CheckCircle2 size={11} className="text-emerald-400" />}
                          <Wrench size={10} /> {s.name}{s.args?.query || s.args?.symbol || s.args?.claim ? `(${(s.args.query || s.args.symbol || s.args.claim).slice(0, 28)})` : ''}
                        </span>
                      ))}
                    </div>
                  )}
                  {m.status && <div className="text-sm text-cyan-300 flex items-center gap-2"><Loader2 size={14} className="animate-spin" />{m.status}</div>}
                  {m.content && <div className="glass rounded-2xl rounded-tl-sm px-4 py-3 text-[14px] text-slate-200 prose-apex"><ReactMarkdown>{m.content}</ReactMarkdown></div>}
                  {m.sources?.length > 0 && (
                    <div className="mt-2 space-y-0.5">
                      {m.sources.map((s, j) => <a key={j} href={s.url} target="_blank" rel="noreferrer" className="flex gap-1.5 text-[11.5px] text-slate-500 hover:text-cyan-300"><span className="text-cyan-400">[{j + 1}]</span><span className="truncate">{s.title}</span><ExternalLink size={10} className="mt-0.5 shrink-0" /></a>)}
                    </div>
                  )}
                </>
              )}
            </div>
            {m.role === 'user' && <div className="w-8 h-8 shrink-0 rounded-lg bg-ink-700 grid place-items-center"><User size={16} className="text-slate-300" /></div>}
          </div>
        ))}
        <div ref={endRef} />
      </div>
      <div className="pb-5 pt-2">
        <div className="glass rounded-2xl flex items-center gap-2 p-2 focus-within:glow-cyan">
          <input value={input} onChange={(e) => setInput(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && send()} placeholder="Ask anything: commute, money, news, tech…" className="flex-1 bg-transparent outline-none px-3 py-2 text-sm text-white placeholder:text-slate-500" />
          <button onClick={() => send()} disabled={busy} className="p-2.5 rounded-xl bg-gradient-to-r from-cyan-400 to-violet-500 text-ink-950 disabled:opacity-50">{busy ? <Loader2 size={16} className="animate-spin" /> : <Send size={16} />}</button>
        </div>
      </div>
    </div>
  )
}
