import { useState } from 'react'
import { Upload } from 'lucide-react'
import { accApi, type PJob } from '../api/client'
import { Badge, ErrorBox, usePoll } from './ui'

/** Push a Universal Playlist to YouTube via the official API (private by default, quota-aware, resumable). */
export function YouTubePush({ playlistId }: { playlistId: string }) {
  const [open, setOpen] = useState(false)
  const [acc] = usePoll(() => accApi.accounts(), [open])
  const [est] = usePoll(() => (open ? accApi.estimate(playlistId) : Promise.resolve(null)), [open, playlistId])
  const [privacy, setPrivacy] = useState('private')
  const [acceptLikely, setAcceptLikely] = useState(true)
  const [target, setTarget] = useState('')
  const [jobId, setJobId] = useState<string | null>(null)
  const [err, setErr] = useState<unknown>()
  const [job, , reloadJob] = usePoll<PJob | null>(() => (jobId ? accApi.job(jobId) : Promise.resolve(null)), [jobId], jobId ? 2000 : 0)
  if (!open) return <button className="btn" onClick={() => setOpen(true)}><Upload size={14} />Push to YouTube</button>
  const yt = acc?.youtube
  return (
    <div className="card mb-4 w-full space-y-3 p-4">
      <div className="flex items-center justify-between"><div className="font-semibold">Push to YouTube (official API)</div><button className="btn btn-ghost" onClick={() => setOpen(false)}>Close</button></div>
      {yt && !yt.connected && <div className="text-sm text-warn">YouTube is not connected. Configure your own OAuth client and connect it in Settings → Connected accounts.</div>}
      {est && <div className="font-mono text-xs text-mute">{est.tracks} tracks · {est.already_mapped} already mapped · needs ~{est.searches} searches (bucket {String(est.quota.search_used)}/{String(est.quota.search_limit)} today) · ~{est.units} units ({String(est.quota.units_used)}/{String(est.quota.units_limit)}) · est. {est.estimated_days} day(s) of quota</div>}
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <label>Visibility <select className="input !inline !w-auto !py-1" value={privacy} onChange={e => setPrivacy(e.target.value)}><option value="private">private</option><option value="unlisted">unlisted</option><option value="public">public</option></select></label>
        <label className="flex items-center gap-1"><input type="checkbox" checked={acceptLikely} onChange={e => setAcceptLikely(e.target.checked)} />auto-accept "likely" matches</label>
        <input className="input !w-64 !py-1" placeholder="append to existing playlist ID (optional)" value={target} onChange={e => setTarget(e.target.value)} />
        <button className="btn btn-primary" disabled={!yt?.connected || !!jobId} onClick={async () => {
          try { const r = await accApi.push(playlistId, { privacy, accept_likely: acceptLikely, target_playlist_id: target || null }); setJobId(r.job_id) } catch (e) { setErr(e) }
        }}>Start</button>
      </div>
      <ErrorBox error={err} />
      {job && (
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2 text-sm"><Badge status={job.status === 'needs_review' ? 'possible' : job.status} >{job.status.replace('_', ' ')}</Badge>
            <span className="font-mono text-xs">added {job.counters.added ?? 0} / {job.counters.total ?? 0} · missing {job.counters.missing ?? 0} · review {job.counters.needs_review ?? 0}</span>
            {job.external_url && <a className="text-xs text-acid" href={job.external_url} target="_blank" rel="noreferrer noopener">open on YouTube</a>}
            {['paused', 'quota_exhausted', 'auth_expired', 'needs_review', 'partial'].includes(job.status) && <button className="btn btn-ghost text-xs" onClick={async () => { await accApi.action(job.id, 'resume'); reloadJob() }}>Resume</button>}
          </div>
          {job.error && <div className="text-xs text-warn">{job.error}{job.retry_at ? ` — resumes after ${new Date(job.retry_at).toLocaleString()}` : ''}</div>}
          {job.items?.filter(i => i.status === 'needs_review').map(i => (
            <div key={i.id} className="rounded border border-line p-2 text-xs">
              <div className="mb-1 font-semibold">{i.artist} — {i.title}{i.version ? ` (${i.version})` : ''}</div>
              {i.candidates.map(c => <button key={c.video_id} className="btn btn-ghost !py-0.5 text-xs" onClick={async () => { await accApi.choose(job.id, i.id, c.video_id); reloadJob() }}>{c.title} <span className="text-mute">({c.score})</span></button>)}
              <button className="btn btn-ghost !py-0.5 text-xs text-mute" onClick={async () => { await accApi.choose(job.id, i.id, null); reloadJob() }}>skip</button>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
