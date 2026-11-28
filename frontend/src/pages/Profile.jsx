import { useEffect, useState } from 'react'
import { CircleMarker, MapContainer, Polyline, TileLayer, Tooltip, useMapEvents } from 'react-leaflet'
import 'leaflet/dist/leaflet.css'
import { Bike, Code2, Mail, MapPin, Save, Wallet } from 'lucide-react'
import { get, post, put } from '../api'
import { Card, SectionTitle } from '../components/ui'

function Picker({ mode, onPick }) {
  useMapEvents({ click: (e) => mode && onPick(e.latlng) })
  return null
}

const list = (v) => (Array.isArray(v) ? v.join(', ') : v || '')
const unlist = (s) => s.split(',').map((x) => x.trim()).filter(Boolean)

export default function Profile() {
  const [p, setP] = useState(null)
  const [tp, setTp] = useState(null)
  const [route, setRoute] = useState(null)
  const [mode, setMode] = useState(null)
  const [saved, setSaved] = useState('')
  const [emailMsg, setEmailMsg] = useState('')

  useEffect(() => {
    get('/api/profile').then(setP)
    get('/api/tech-profile').then(setTp)
    get('/api/commute/latest').then((c) => setRoute(c?.route?.coords || null)).catch(() => {})
  }, [])

  if (!p || !tp) return <div className="p-8 text-slate-400">Loading…</div>
  const set = (k, v) => setP({ ...p, [k]: v })
  const setT = (k, v) => setTp({ ...tp, [k]: v })

  const save = async () => {
    await put('/api/profile', p)
    await put('/api/tech-profile', tp)
    setSaved('Saved ✓ Agents will use this on the next run')
    setTimeout(() => setSaved(''), 3000)
  }
  const testEmail = async () => {
    setEmailMsg('Sending…')
    await put('/api/profile', p)
    try { const r = await post('/api/email/test'); setEmailMsg(r.message) } catch (e) { setEmailMsg(e.message) }
  }

  return (
    <div className="p-4 md:p-8 max-w-[1400px] mx-auto space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl md:text-3xl font-extrabold text-white tracking-tight">My Context</h1>
          <p className="text-slate-400 text-sm">The more context you give it, the better its decisions. Everything stays in a local SQLite file on your machine.</p>
        </div>
        <div className="flex items-center gap-3">
          {saved && <span className="text-xs text-emerald-300">{saved}</span>}
          <button onClick={save} className="flex items-center gap-2 px-4 py-2 rounded-xl bg-gradient-to-r from-cyan-400 to-violet-500 text-ink-950 font-semibold text-sm"><Save size={15} /> Save</button>
        </div>
      </div>

      <div className="grid lg:grid-cols-2 gap-5">
        <Card className="p-5 space-y-4">
          <SectionTitle icon={Bike}>Commute</SectionTitle>
          <div className="grid grid-cols-2 gap-3">
            <F label="Name"><input className="inp w-full" value={p.name} onChange={(e) => set('name', e.target.value)} /></F>
            <F label="City"><input className="inp w-full" value={p.city} onChange={(e) => set('city', e.target.value)} /></F>
            <F label="Home label"><input className="inp w-full" value={p.home.label} onChange={(e) => set('home', { ...p.home, label: e.target.value })} /></F>
            <F label="Office label"><input className="inp w-full" value={p.office.label} onChange={(e) => set('office', { ...p.office, label: e.target.value })} /></F>
            <F label="Vehicle">
              <select className="inp w-full" value={p.vehicle} onChange={(e) => set('vehicle', e.target.value)}>
                {['bike', 'scooter', 'bicycle', 'car', 'bus', 'metro'].map((v) => <option key={v}>{v}</option>)}
              </select>
            </F>
            <div className="grid grid-cols-2 gap-2">
              <F label="Leave home"><input type="time" className="inp w-full" value={p.commute_out} onChange={(e) => set('commute_out', e.target.value)} /></F>
              <F label="Leave office"><input type="time" className="inp w-full" value={p.commute_back} onChange={(e) => set('commute_back', e.target.value)} /></F>
            </div>
          </div>
          <F label="Route landmarks (comma separated; used to match closures & waterlogging news)"><input className="inp w-full" value={list(p.route_landmarks)} onChange={(e) => set('route_landmarks', unlist(e.target.value))} /></F>
          <F label="Alternatives when the bike is a bad idea"><input className="inp w-full" value={p.alt_modes} onChange={(e) => set('alt_modes', e.target.value)} /></F>
          <div>
            <div className="flex gap-2 mb-2">
              <button onClick={() => setMode(mode === 'home' ? null : 'home')} className={`text-xs px-3 py-1.5 rounded-lg border flex items-center gap-1 ${mode === 'home' ? 'border-emerald-400 text-emerald-200 bg-emerald-400/10' : 'border-ink-600 text-slate-400'}`}><MapPin size={12} /> Set home on map</button>
              <button onClick={() => setMode(mode === 'office' ? null : 'office')} className={`text-xs px-3 py-1.5 rounded-lg border flex items-center gap-1 ${mode === 'office' ? 'border-violet-400 text-violet-200 bg-violet-400/10' : 'border-ink-600 text-slate-400'}`}><MapPin size={12} /> Set office on map</button>
              {mode && <span className="text-[11px] text-slate-400 self-center">Click the map…</span>}
            </div>
            <div className="h-72 rounded-xl overflow-hidden border border-ink-700">
              <MapContainer center={[(p.home.lat + p.office.lat) / 2, (p.home.lon + p.office.lon) / 2]} zoom={12} style={{ height: '100%' }}>
                <TileLayer url="https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png" attribution="&copy; OpenStreetMap &copy; CARTO" />
                <Picker mode={mode} onPick={(ll) => { set(mode, { ...p[mode], lat: +ll.lat.toFixed(5), lon: +ll.lng.toFixed(5) }); setMode(null) }} />
                {route && <Polyline positions={route} pathOptions={{ color: '#22d3ee', weight: 4, opacity: 0.8 }} />}
                <CircleMarker center={[p.home.lat, p.home.lon]} radius={9} pathOptions={{ color: '#10b981', fillOpacity: 0.9 }}><Tooltip permanent direction="top">Home</Tooltip></CircleMarker>
                <CircleMarker center={[p.office.lat, p.office.lon]} radius={9} pathOptions={{ color: '#a78bfa', fillOpacity: 0.9 }}><Tooltip permanent direction="top">Office</Tooltip></CircleMarker>
              </MapContainer>
            </div>
          </div>
        </Card>

        <div className="space-y-5">
          <Card className="p-5 space-y-3">
            <SectionTitle icon={Wallet}>Money</SectionTitle>
            <div className="grid grid-cols-3 gap-3">
              <F label="Risk profile">
                <select className="inp w-full" value={p.risk_profile} onChange={(e) => set('risk_profile', e.target.value)}>
                  {['conservative', 'moderate', 'aggressive'].map((v) => <option key={v}>{v}</option>)}
                </select>
              </F>
              <F label="Idle cash ₹"><input type="number" className="inp w-full" value={p.idle_cash} onChange={(e) => set('idle_cash', +e.target.value)} /></F>
              <F label="Monthly SIP ₹"><input type="number" className="inp w-full" value={p.monthly_sip} onChange={(e) => set('monthly_sip', +e.target.value)} /></F>
            </div>
            <F label="Interests"><input className="inp w-full" value={list(p.interests)} onChange={(e) => set('interests', unlist(e.target.value))} /></F>
            <F label="Household context (helps life/household forecasts)"><input className="inp w-full" value={list(p.household)} onChange={(e) => set('household', unlist(e.target.value))} /></F>
            <div className="text-[11.5px] text-slate-500">Holdings are managed on the Portfolio page.</div>
          </Card>

          <Card className="p-5 space-y-3">
            <SectionTitle icon={Code2}>Tech profile (for Tech Radar)</SectionTitle>
            <F label="Role"><input className="inp w-full" value={tp.role} onChange={(e) => setT('role', e.target.value)} /></F>
            <F label="Skills / stack"><input className="inp w-full" value={list(tp.skills)} onChange={(e) => setT('skills', unlist(e.target.value))} /></F>
            <F label="Current projects"><input className="inp w-full" value={list(tp.projects)} onChange={(e) => setT('projects', unlist(e.target.value))} /></F>
            <F label="Learning goals"><input className="inp w-full" value={list(tp.learning_goals)} onChange={(e) => setT('learning_goals', unlist(e.target.value))} /></F>
            <F label="Dependencies (paste requirements.txt lines or pkg@version) — checked for CVEs">
              <textarea rows={5} className="inp w-full font-mono text-xs" value={tp.dependencies} onChange={(e) => setT('dependencies', e.target.value)} />
            </F>
          </Card>

          <Card className="p-5 space-y-3">
            <SectionTitle icon={Mail}>Daily brief delivery</SectionTitle>
            <div className="grid grid-cols-3 gap-3">
              <F label="Email" className="col-span-2"><input type="email" className="inp w-full" value={p.email} onChange={(e) => set('email', e.target.value)} placeholder="you@example.com" /></F>
              <F label="Brief time"><input type="time" className="inp w-full" value={p.brief_time} onChange={(e) => set('brief_time', e.target.value)} /></F>
            </div>
            <div className="flex items-center gap-3">
              <button onClick={testEmail} className="text-xs px-3 py-1.5 rounded-lg border border-cyan-400/40 text-cyan-200">Send test email (latest brief)</button>
              <a href="/api/email/preview" target="_blank" rel="noreferrer" className="text-xs text-slate-400 hover:text-white">Preview email →</a>
              {emailMsg && <span className="text-xs text-slate-400">{emailMsg}</span>}
            </div>
          </Card>
        </div>
      </div>
    </div>
  )
}

function F({ label, children, className = '' }) {
  return <label className={`block ${className}`}><span className="lbl">{label}</span>{children}</label>
}
