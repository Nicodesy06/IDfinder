import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Eye, Layers, RefreshCw, Star } from 'lucide-react'
import { api, fmtTime } from '../api/client'
import { Badge, Empty, ErrorBox, PageHeader, usePoll } from '../components/ui'

export default function Unknowns() {
  const [onlyWatch, setOnlyWatch] = useState(false)
  const [onlyRepeats, setOnlyRepeats] = useState(false)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<string>()
  const [err, setErr] = useState<unknown>()
  const [list, error, reload] = usePoll(() => api.unknowns(), [], 0)
  const items = (list ?? []).filter(u => (!onlyWatch || u.watchlist) && (!onlyRepeats || u.cluster_id))
    .sort((a, b) => onlyRepeats ? (a.cluster_id ?? '').localeCompare(b.cluster_id ?? '') : 0)
  const clusterNo = new Map<string, number>()
  for (const u of list ?? []) if (u.cluster_id && !clusterNo.has(u.cluster_id)) clusterNo.set(u.cluster_id, clusterNo.size + 1)
  return (
    <div>
      <PageHeader title="Unknown IDs" sub="Regions no provider could identify. Unknown ≠ unreleased."
        actions={<div className="flex items-center gap-3">
          <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={onlyWatch} onChange={e => setOnlyWatch(e.target.checked)} />Watchlist only</label>
          <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={onlyRepeats} onChange={e => setOnlyRepeats(e.target.checked)} />Repeats only</label>
          <button className="btn" disabled={busy} title="Fingerprint unknown regions and group the ones that share the same audio across sets" onClick={async () => {
            setBusy(true); setErr(undefined)
            try { const r = await api.clusterUnknowns(); setMsg(`${r.regions} regions compared · ${r.clusters} repeated unknown(s) across ${r.clustered_regions} regions${r.failed ? ` · ${r.failed} failed to decode` : ''}`); reload() } catch (e) { setErr(e) } finally { setBusy(false) }
          }}><Layers size={14} />{busy ? 'Comparing…' : 'Find repeats across sets'}</button>
        </div>} />
      <ErrorBox error={error ?? err} />
      {msg && <div className="mb-3 text-xs text-info">{msg} — a repeat means the same unidentified audio, not an identification.</div>}
      {list && items.length === 0 && <Empty>No unknown regions.</Empty>}
      {items.length > 0 && (
        <div className="card overflow-x-auto">
          <table className="dense w-full">
            <thead><tr><th>Set</th><th>Repeat</th><th>Region</th><th>Length</th><th>Attempts</th><th>Transforms</th><th>Status</th><th>Notes</th><th></th></tr></thead>
            <tbody>
              {items.map(u => (
                <tr key={u.id}>
                  <td><Link className="hover:text-acid" to={`/sets/${u.set_id}`}>{u.set_title}</Link><div className="text-xs text-mute">{u.dj}</div></td>
                  <td>{u.cluster_id ? <span className="rounded border border-acid/40 px-1.5 py-0.5 font-mono text-xs text-acid" title={`same audio as ${u.cluster_size - 1} other region(s)`}>#{clusterNo.get(u.cluster_id)} ×{u.cluster_size}</span> : <span className="text-mute">—</span>}</td>
                  <td className="font-mono">{fmtTime(u.start_ms)}–{fmtTime(u.end_ms)}</td>
                  <td className="font-mono">{fmtTime(u.end_ms - u.start_ms)}</td>
                  <td className="font-mono">{u.attempts}</td>
                  <td className="text-xs text-mute">{u.transforms_tried.join(', ')}</td>
                  <td>
                    <select className="input !w-auto !py-0.5 text-xs" value={u.status} onChange={async e => { await api.patchUnknown(u.id, { status: e.target.value }); reload() }}>
                      {['unresolved', 'possible_alternate_version', 'possible_unreleased', 'verified_unreleased'].map(s => <option key={s} value={s}>{s.replaceAll('_', ' ')}</option>)}
                    </select>
                  </td>
                  <td><input className="input !py-0.5 text-xs" defaultValue={u.notes ?? ''} onBlur={async e => { if (e.target.value !== (u.notes ?? '')) await api.patchUnknown(u.id, { notes: e.target.value }) }} /></td>
                  <td className="whitespace-nowrap">
                    <button className={`btn btn-ghost ${u.watchlist ? 'text-acid' : ''}`} title="Watchlist" onClick={async () => { await api.patchUnknown(u.id, { watchlist: !u.watchlist }); reload() }}><Eye size={14} /></button>
                    <button className={`btn btn-ghost ${u.favorite ? 'text-acid' : ''}`} title="Favorite" onClick={async () => { await api.patchUnknown(u.id, { favorite: !u.favorite }); reload() }}><Star size={14} /></button>
                    <button className="btn btn-ghost" title="Rescan region (Hunter)" onClick={async () => { await api.rescanUnknown(u.id); reload() }}><RefreshCw size={14} /></button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="mt-3 text-xs text-mute"><Badge status="unknown">tip</Badge> Index more of your library and rescan: local fingerprints are re-checked against new tracks automatically.</div>
    </div>
  )
}
