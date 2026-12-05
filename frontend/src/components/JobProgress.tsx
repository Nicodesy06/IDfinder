import { Pause, Play, X } from 'lucide-react'
import { api, fmtTime, type Job } from '../api/client'
import { Badge } from './ui'

const PHASES: Record<string, string> = {
  pending: 'Waiting', coarse: 'Coarse scan', gap: 'Deep gap scan', boundary: 'Transition refine',
  recovery: 'Recovery (pitch/tempo, channels)', extend: 'Confirm transformed matches', recheck: 'Hidden-track recheck', done: 'Done',
}

export function JobProgress({ job, onChange }: { job: Job; onChange?: () => void }) {
  const w = job.windows ?? {}
  const done = (w.done ?? 0) + (w.error ?? 0) + (w.skipped ?? 0)
  const pending = w.pending ?? 0
  const c = job.counters ?? {}
  const act = async (a: 'pause' | 'resume' | 'cancel') => { await api.jobAction(job.id, a); onChange?.() }
  const active = ['queued', 'running', 'rate_limited'].includes(job.status)
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <Badge status={job.status} />
        <span className="text-sm font-semibold">{PHASES[job.phase] ?? job.phase}</span>
        <span className="text-xs text-mute uppercase">{job.mode} · {job.providers.join(', ')}</span>
        <div className="ml-auto flex gap-1">
          {active && <button className="btn btn-ghost" onClick={() => act('pause')} title="Pause"><Pause size={14} /></button>}
          {['paused', 'failed', 'rate_limited'].includes(job.status) && <button className="btn btn-ghost" onClick={() => act('resume')} title="Resume"><Play size={14} /></button>}
          {(active || job.status === 'paused') && <button className="btn btn-ghost" onClick={() => act('cancel')} title="Cancel"><X size={14} /></button>}
        </div>
      </div>
      {/* Real counters only: windows queried in this pass vs still queued. No invented percentages. */}
      <div className="grid grid-cols-2 gap-x-4 gap-y-1 font-mono text-xs text-mute sm:grid-cols-4">
        <span>windows done <b className="text-text">{done}</b></span>
        <span>queued in pass <b className="text-text">{pending}</b></span>
        <span>matches <b className="text-ok">{c.matches ?? 0}</b></span>
        <span>no match <b className="text-text">{c.no_match ?? 0}</b></span>
        <span>cache hits <b className="text-text">{c.cache_hits ?? 0}</b></span>
        <span>errors <b className={c.errors ? 'text-bad' : 'text-text'}>{c.errors ?? 0}</b></span>
        {job.external_budget > 0 && job.providers.some(p => p !== 'local') && <span>external {job.external_used}/{job.external_budget}</span>}
        {c.duration_ms ? <span>audio queried {fmtTime(c.queried_ms)} / {fmtTime(c.duration_ms)}</span> : null}
      </div>
      {job.status === 'rate_limited' && <div className="text-xs text-warn">Provider rate limit reached. Paused until {job.retry_at ? new Date(job.retry_at + 'Z').toLocaleTimeString() : 'later'}; no bypass is attempted.</div>}
      {job.error && <div className="text-xs text-bad">{job.error}</div>}
    </div>
  )
}
