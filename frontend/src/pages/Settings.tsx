import { Fragment, useState } from 'react'
import { api } from '../api/client'
import { Badge, ErrorBox, PageHeader, usePoll } from '../components/ui'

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
            </div>
            {p.name === 'shazam' ? (
              p.enabled ? <button className="btn" onClick={() => toggle('shazam', false)}>Disable</button>
                : <button className="btn" disabled={p.state === 'not_installed'} onClick={() => {
                  if (window.confirm('ShazamIO uses an unofficial endpoint. Access and permission are NOT guaranteed and may violate the service terms. Enable only if the applicable conditions allow your use. Continue?')) void toggle('shazam', true, true)
                }}>Enable (opt-in)</button>
            ) : <button className="btn" onClick={() => toggle(p.name, !p.enabled)}>{p.enabled ? 'Disable' : 'Enable'}</button>}
          </div>
        ))}
      </div>
      <h2 className="label mb-2 mt-6">Playlist destinations</h2>
      <div className="card p-4 text-sm text-mute">Soundiiz-compatible TXT export is available from each set (Export → Soundiiz TXT, blocks of 200). YouTube (official API, OAuth) is not configured yet.</div>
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
