import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, fmtTime } from '../api/client'
import { Badge, Empty, ErrorBox, PageHeader, usePoll } from '../components/ui'

export default function Sets() {
  const [q, setQ] = useState('')
  const [sets, error] = usePoll(() => api.sets(q || undefined), [q], 5000)
  return (
    <div>
      <PageHeader title="DJ Sets" actions={<input className="input !w-64" placeholder="Search sets / DJs" value={q} onChange={e => setQ(e.target.value)} />} />
      <ErrorBox error={error} />
      {sets && sets.length === 0 && <Empty>No sets yet. Start with <Link className="text-acid" to="/scan">New Scan</Link>.</Empty>}
      {sets && sets.length > 0 && (
        <div className="card overflow-x-auto">
          <table className="dense w-full">
            <thead><tr><th>Set</th><th>DJ</th><th>Length</th><th>Identified</th><th>Last scan</th><th>Added</th></tr></thead>
            <tbody>
              {sets.map(s => (
                <tr key={s.id}>
                  <td><Link className="font-semibold hover:text-acid" to={`/sets/${s.id}`}>{s.title}</Link></td>
                  <td className="text-mute">{s.dj ?? '—'}</td>
                  <td className="font-mono">{fmtTime(s.duration_ms)}</td>
                  <td className="font-mono">{s.identified ?? 0}</td>
                  <td>{s.latest_job ? <Badge status={s.latest_job.status}>{`${s.latest_job.mode} · ${s.latest_job.status.replace('_', ' ')}`}</Badge> : <span className="text-mute">never</span>}</td>
                  <td className="text-mute">{new Date(s.created_at).toLocaleDateString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
