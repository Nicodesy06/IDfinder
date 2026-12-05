import { Link } from 'react-router-dom'
import { api, fmtTime } from '../api/client'
import { JobProgress } from '../components/JobProgress'
import { Empty, PageHeader, Stat, usePoll } from '../components/ui'

export default function Dashboard() {
  const [st] = usePoll(() => api.status(), [])
  const [sets] = usePoll(() => api.sets(), [], 5000)
  const [jobs, , reload] = usePoll(() => api.jobs(), [], 2000)
  const [unk] = usePoll(() => api.unknowns(), [])
  const [tracks] = usePoll(() => api.tracks(), [])
  const active = (jobs ?? []).filter(j => ['queued', 'running', 'rate_limited', 'paused'].includes(j.status))
  return (
    <div>
      <PageHeader title="Dashboard" actions={<Link to="/scan" className="btn btn-primary">New Scan</Link>} />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <Stat label="Sets" value={sets?.length ?? '—'} />
        <Stat label="Identified tracks" value={tracks?.length ?? '—'} hint="distinct recordings" />
        <Stat label="Unknown regions" value={unk?.length ?? '—'} />
        <Stat label="Library" value={st?.library_tracks ?? '—'} hint="indexed files" />
        <Stat label="Providers" value={st?.enabled_providers.join(', ') || 'none'} />
      </div>
      <h2 className="label mb-2 mt-6">Active jobs</h2>
      {active.length === 0 ? <Empty>Nothing running.</Empty> : active.map(j => (
        <div key={j.id} className="card mb-2 p-4"><Link to={`/sets/${j.set_id}`} className="mb-2 block font-semibold hover:text-acid">{j.set_title}</Link><JobProgress job={j} onChange={reload} /></div>
      ))}
      <h2 className="label mb-2 mt-6">Recent sets</h2>
      <div className="grid gap-2 md:grid-cols-2">
        {(sets ?? []).slice(0, 6).map(s => (
          <Link key={s.id} to={`/sets/${s.id}`} className="card flex items-center justify-between p-3 hover:border-mute">
            <div><div className="font-semibold">{s.title}</div><div className="text-xs text-mute">{s.dj ?? 'Unknown DJ'} · {fmtTime(s.duration_ms)}</div></div>
            <div className="font-mono text-sm">{s.identified ?? 0} IDs</div>
          </Link>
        ))}
      </div>
    </div>
  )
}
