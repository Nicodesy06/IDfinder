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
      {job.pass_planned != null && job.pass_planned > 0 && (() => {
        const planned = job.pass_planned
        const left = Math.min(pending, planned)
        const doneInPass = planned - left
        const pct = Math.round((doneInPass / planned) * 100)
        const nPasses = job.passes?.length ?? 1
        return (
          <div>
            <div className="mb-1 flex justify-between font-mono text-xs text-mute">
              <span>pass {Math.min(job.pass_index + 1, nPasses)}/{nPasses} · {PHASES[job.phase] ?? job.phase}</span>
              <span><b className="text-text">{doneInPass}</b>/{planned} windows · <b className="text-acid">{pct}%</b></span>
            </div>
            <div className="h-1.5 w-full overflow-hidden rounded bg-panel2"><div className="h-full bg-acid transition-all" style={{ width: `${pct}%` }} /></div>
            {nPasses > 1 && <div className="mt-1 text-[10px] text-mute">Later passes are planned from what earlier passes found, so their size is known only when they start.</div>}
          </div>
        )
      })()}
      {(() => {
        // ETA from measured wall time per request (includes provider pacing); shown only once measured
        const pend = job.pending_by_provider ?? {}
        let ms = 0, known = true, any = false
        for (const [p, n] of Object.entries(pend)) {
          if (!n) continue
          any = true
          const cnt = c[`n_${p}`] ?? 0
          if (!cnt) { known = false; continue }
          ms += n * ((c[`t_${p}_ms`] ?? 0) / cnt)
        }
        const avgSh = c.n_shazam ? (c.t_shazam_ms ?? 0) / c.n_shazam / 1000 : null
        if (!any && avgSh == null) return null
        return (
          <div className="flex flex-wrap gap-x-4 font-mono text-xs text-mute">
            {any && known && <span><b className="text-text">{ms < 60000 ? '< 1 min' : ms < 3600000 ? `≈ ${Math.round(ms / 60000)} min` : `≈ ${Math.floor(ms / 3600000)} h ${Math.round((ms % 3600000) / 60000)} min`}</b> left in this pass</span>}
            {avgSh != null && <span>Shazam: {avgSh.toFixed(1)} s per request</span>}
            {(c.skipped_covered ?? 0) > 0 && <span>{c.skipped_covered} Shazam request(s) saved (already found in your library)</span>}
          </div>
        )
      })()}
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
      {!job.error && ((c.errors ?? 0) > 0 || job.status === 'rate_limited') && job.last_error && <div className="break-all font-mono text-xs text-bad">last error: {job.last_error}</div>}
    </div>
  )
}
