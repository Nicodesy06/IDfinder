import { Fragment, useState } from 'react'
import { accApi, api } from '../api/client'
import { Badge, ErrorBox, PageHeader, usePoll } from '../components/ui'
import { askConfirm } from '../components/Dialog'

export default function Settings() {
  const [st, error, reload] = usePoll(() => api.status(), [])
  const [diag] = usePoll(() => api.diagnostics(), [])
  const [msg, setMsg] = useState<string>()
  const [err, setErr] = useState<unknown>()
  const toggle = async (name: string, enabled: boolean, accepted_terms?: boolean) => {
    setErr(undefined)
    try { await api.setProvider({ name, enabled, accepted_terms }); reload() } catch (e) { setErr(e) }
  }
  return (
    <div className="max-w-3xl">
      <PageHeader title="Settings" sub="Providers, connected accounts and diagnostics." />
      <ErrorBox error={error ?? err} />
      <h2 className="label mb-2">Recognition providers</h2>
      <div className="space-y-2">
        {st?.providers.map(p => (
          <div key={p.name} className="card flex flex-wrap items-center gap-3 p-4">
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2 font-semibold">{p.label} <Badge status={p.state} />{p.external && <span className="text-[10px] uppercase text-warn">sends audio fingerprints over the network</span>}</div>
              <div className="text-xs text-mute">{p.detail}</div>
              {p.name === 'shazam' && p.state !== 'not_installed' && (
                <label className="mt-2 flex flex-wrap items-center gap-2 text-xs text-mute">pause between requests
                  <select className="input !inline !w-auto !py-0.5 text-xs" value={String((p as { min_interval_s?: number }).min_interval_s ?? 6)}
                    onChange={async e => { await api.setProvider({ name: 'shazam', min_interval_s: Number(e.target.value) }); reload() }}>
                    {[3, 4, 5, 6, 8, 10].map(v => <option key={v} value={v}>{v} s{v === 6 ? ' (default)' : v === 3 ? ' (fastest, higher block risk)' : ''}</option>)}
                  </select>
                  <span>Shorter = faster scans; if Shazam starts refusing, the scan pauses by itself and resumes later.</span>
                </label>
              )}
              {p.name === 'shazam' && p.enabled && <ShazamTest />}
            </div>
            {p.name === 'shazam' ? (
              p.enabled ? <button className="btn" onClick={() => toggle('shazam', false)}>Disable</button>
                : <button className="btn" disabled={p.state === 'not_installed'} onClick={async () => {
                  if (await askConfirm('ShazamIO uses an unofficial endpoint. Access and permission are NOT guaranteed and may violate the service terms.\n\nAudio excerpts (12 s) are sent over the network. Enable only if the applicable conditions allow your use.', 'Enable ShazamIO')) void toggle('shazam', true, true)
                }}>Enable (opt-in)</button>
            ) : <button className="btn" onClick={() => toggle(p.name, !p.enabled)}>{p.enabled ? 'Disable' : 'Enable'}</button>}
          </div>
        ))}
      </div>
      <h2 className="label mb-2 mt-6">Watchlist rescans</h2>
      <Watchlist />
      <h2 className="label mb-2 mt-6">Connected accounts</h2>
      <Accounts />
      <h2 className="label mb-2 mt-6">Maintenance</h2>
      <div className="card space-y-2 p-4 text-sm">
        <button className="btn" onClick={async () => { const b = await api.backup(); setMsg(`Backup written: ${b.path}`) }}>Backup database now</button>
        {msg && <div className="text-ok">{msg}</div>}
        <div className="grid grid-cols-[160px_1fr] gap-1 pt-2 font-mono text-xs">
          {st && <><span className="text-mute">version</span><span>{st.version}</span><span className="text-mute">index entries</span><span>{st.index_entries}</span></>}
          {diag && Object.entries(diag).map(([k, v]) => <Fragment key={k}><span className="text-mute">{k}</span><span className="break-all">{String(v)}</span></Fragment>)}
        </div>
      </div>
    </div>
  )
}

function Accounts() {
  const [acc, error, reload] = usePoll(() => accApi.accounts(), [])
  const [cid, setCid] = useState(''), [cs, setCs] = useState('')
  const [msg, setMsg] = useState<string>()
  const yt = acc?.youtube
  return (
    <div className="space-y-2">
      <ErrorBox error={error} />
      <div className="card space-y-2 p-4 text-sm">
        <div className="flex items-center gap-2 font-semibold">YouTube (official Data API) {yt && <Badge status={yt.state === 'ready' ? 'ready' : yt.state === 'auth_required' ? 'experimental' : 'not_installed'}>{yt.state.replace('_', ' ')}</Badge>}</div>
        <div className="text-xs text-mute">{yt?.note} Playlists are created private by default. Secrets are stored in: {acc?.secret_store}.</div>
        {yt && <div className="font-mono text-xs text-mute">quota today (PT): search {String(yt.quota.search_used)}/{String(yt.quota.search_limit)} · units {String(yt.quota.units_used)}/{String(yt.quota.units_limit)}</div>}
        {yt && !yt.configured && (
          <div className="grid gap-2 sm:grid-cols-[1fr_1fr_auto]">
            <input className="input" placeholder="OAuth client ID (Desktop app)" value={cid} onChange={e => setCid(e.target.value)} />
            <input className="input" type="password" placeholder="client secret (if issued)" value={cs} onChange={e => setCs(e.target.value)} />
            <button className="btn" disabled={cid.length < 10} onClick={async () => { await accApi.setClient(cid, cs); setCid(''); setCs(''); reload() }}>Save</button>
          </div>
        )}
        <div className="flex gap-2">
          {yt?.configured && !yt.connected && <button className="btn btn-primary" onClick={async () => { const r = await accApi.connect(); if (!r.opened_browser) window.open(r.auth_url, '_blank', 'noopener'); setMsg('Complete the Google consent in your browser, then come back here.') }}>Connect</button>}
          {yt?.connected && <button className="btn" onClick={async () => { await accApi.disconnect(); reload() }}>Disconnect</button>}
          {yt?.configured && <button className="btn btn-ghost" onClick={reload}>Refresh status</button>}
        </div>
        {msg && <div className="text-xs text-info">{msg}</div>}
      </div>
      <div className="card p-4 text-xs text-mute">Spotify: subscription required (Development Mode needs the app owner's Premium) · SoundCloud: new API apps require Artist Pro · Soundiiz: export only (TXT/CSV, ≤200 tracks per transfer) · Apple Music / Deezer: links and exports only.</div>
    </div>
  )
}

function Watchlist() {
  const [w, error, reload] = usePoll(() => api.watchlist(), [])
  const [msg, setMsg] = useState<string>()
  if (!w) return <ErrorBox error={error} />
  const save = async (b: Parameters<typeof api.setWatchlist>[0]) => { await api.setWatchlist(b); reload() }
  return (
    <div className="card flex flex-wrap items-center gap-4 p-4 text-sm">
      <label className="flex items-center gap-1.5"><input type="checkbox" checked={w.enabled} onChange={e => save({ enabled: e.target.checked })} />Rescan watchlisted unknowns automatically</label>
      <label>every <input className="input !inline !w-20 !py-1" type="number" min={1} defaultValue={w.interval_hours} onBlur={e => { const v = Number(e.target.value); if (v >= 1 && v !== w.interval_hours) save({ interval_hours: v }) }} /> h</label>
      <label>mode <select className="input !inline !w-auto !py-1" value={w.mode} onChange={e => save({ mode: e.target.value })}>{['fast', 'deep', 'hunter'].map(m => <option key={m}>{m}</option>)}</select></label>
      <button className="btn btn-ghost" onClick={async () => { const r = await api.runWatchlist(); setMsg(`${r.job_ids.length} rescan(s) queued`) }}>Run now</button>
      <span className="text-xs text-mute">Also re-queued whenever the library index changes. Uses only enabled providers and their quotas.</span>
      {msg && <span className="text-xs text-info">{msg}</span>}
    </div>
  )
}

const STEP_LABEL: Record<string, string> = { dns: 'Find server (DNS)', tls: 'Secure connection (TLS)', request: 'Shazam answer' }

function ShazamTest() {
  const [busy, setBusy] = useState(false)
  const [res, setRes] = useState<Awaited<ReturnType<typeof api.testShazam>> | null>(null)
  const [err, setErr] = useState<unknown>()
  return (
    <div className="mt-2 text-xs">
      <button className="btn btn-ghost !py-0.5 text-xs" disabled={busy} onClick={async () => {
        setBusy(true); setErr(undefined); setRes(null)
        try { setRes(await api.testShazam()) } catch (e) { setErr(e) } finally { setBusy(false) }
      }}>{busy ? 'Testing… (up to ~40 s)' : 'Test connection to Shazam'}</button>
      <ErrorBox error={err} />
      {res && (
        <div className="mt-1 space-y-0.5 font-mono">
          {res.steps.map(st => (
            <div key={st.step} className={st.ok ? 'text-ok' : 'text-bad'}>
              {st.ok ? '✓' : '✗'} {STEP_LABEL[st.step] ?? st.step} — {(st.ms / 1000).toFixed(1)} s — <span className="break-all text-mute">{st.detail}</span>
            </div>
          ))}
          <div className="text-mute">Sends a synthetic test tone, never your audio.</div>
        </div>
      )}
    </div>
  )
}
