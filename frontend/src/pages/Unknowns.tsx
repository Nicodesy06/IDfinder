import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Eye, RefreshCw, Star } from 'lucide-react'
import { api, fmtTime } from '../api/client'
import { Badge, Empty, ErrorBox, PageHeader, usePoll } from '../components/ui'

export default function Unknowns() {
  const [onlyWatch, setOnlyWatch] = useState(false)
  const [list, error, reload] = usePoll(() => api.unknowns(), [], 0)
  const items = (list ?? []).filter(u => !onlyWatch || u.watchlist)
  return (
    <div>
      <PageHeader title="Unknown IDs" sub="Regions no provider could identify. Unknown ≠ unreleased."
        actions={<label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={onlyWatch} onChange={e => setOnlyWatch(e.target.checked)} />Watchlist only</label>} />
      <ErrorBox error={error} />
      {list && items.length === 0 && <Empty>No unknown regions.</Empty>}
      {items.length > 0 && (
        <div className="card overflow-x-auto">
          <table className="dense w-full">
            <thead><tr><th>Set</th><th>Region</th><th>Length</th><th>Attempts</th><th>Transforms</th><th>Status</th><th>Notes</th><th></th></tr></thead>
            <tbody>
              {items.map(u => (
                <tr key={u.id}>
                  <td><Link className="hover:text-acid" to={`/sets/${u.set_id}`}>{u.set_title}</Link><div className="text-xs text-mute">{u.dj}</div></td>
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
