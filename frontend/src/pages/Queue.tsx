import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { JobProgress } from '../components/JobProgress'
import { Empty, ErrorBox, PageHeader, usePoll } from '../components/ui'

export default function Queue() {
  const [jobs, error, reload] = usePoll(() => api.jobs(), [], 2000)
  return (
    <div>
      <PageHeader title="Queue" sub="Persistent scan jobs. They survive restarts and resume from the last checkpoint." />
      <ErrorBox error={error} />
      {jobs && jobs.length === 0 && <Empty>No jobs yet.</Empty>}
      <div className="space-y-3">
        {jobs?.map(j => (
          <div key={j.id} className="card p-4">
            <div className="mb-2 flex items-center justify-between">
              <Link to={`/sets/${j.set_id}`} className="font-semibold hover:text-acid">{j.set_title ?? j.set_id}</Link>
              <span className="text-xs text-mute">{new Date(j.created_at).toLocaleString()}</span>
            </div>
            <JobProgress job={j} onChange={reload} />
          </div>
        ))}
      </div>
    </div>
  )
}
