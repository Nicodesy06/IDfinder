import { useMemo, useRef, useState } from 'react'
import { useParams } from 'react-router-dom'
import { Check, Download, Pencil, Play, Plus, RefreshCw, X } from 'lucide-react'
import { api, fmtTime, plApi, type Evidence, type Row } from '../api/client'
import { JobProgress } from '../components/JobProgress'
import { Player, type PlayerHandle } from '../components/Player'
import { AddToPlaylist } from '../components/AddToPlaylist'
import { Badge, ErrorBox, PageHeader, usePoll } from '../components/ui'

const EXPORTS = ['txt', 'youtube', 'csv', 'json', 'md', 'cue', 'm3u8', 'soundiiz']

export default function SetDetail() {
  const { id = '' } = useParams()
  const [set, setErr, reloadSet] = usePoll(() => api.set(id), [id], 3000)
  const running = set?.latest_job && ['queued', 'running', 'rate_limited'].includes(set.latest_job.status)
  const [rows, rowsErr, reloadRows] = usePoll(() => api.tracklist(id), [id, set?.latest_job?.counters?.fusion_rev, set?.latest_job?.status], 0)
  const scanning = !!set?.latest_job && ['queued', 'running', 'rate_limited', 'paused'].includes(set.latest_job.status)
  const [scanMap] = usePoll(() => (scanning ? api.scanMap(id) : Promise.resolve(null)), [id, scanning], scanning ? 3000 : 0)
  const player = useRef<PlayerHandle>(null)
  const [filter, setFilter] = useState('')
  const [showPossible, setShowPossible] = useState(true)
  const [selected, setSelected] = useState<Row | null>(null)
  const [error, setError] = useState<unknown>()

  const visible = useMemo(() => (rows ?? []).filter(r =>
    (showPossible || !['possible', 'conflict'].includes(r.status)) &&
    (!filter || `${r.artist} ${r.title} ${r.version ?? ''} ${r.label ?? ''}`.toLowerCase().includes(filter.toLowerCase()))), [rows, filter, showPossible])

  const stats = useMemo(() => {
    const r = rows ?? []
    return { confirmed: r.filter(x => x.status === 'confirmed' || x.status === 'manual').length,
      likely: r.filter(x => x.status === 'likely').length, possible: r.filter(x => x.status === 'possible' || x.status === 'conflict').length,
      unknown: r.filter(x => x.kind === 'unknown').length }
  }, [rows])

  const rescan = async (mode: string) => { try { await api.scan(id, mode); reloadSet() } catch (e) { setError(e) } }
  const reload = () => { reloadRows(); reloadSet() }

  if (setErr) return <ErrorBox error={setErr} />
  if (!set) return <div className="text-mute">Loading…</div>
  return (
    <div>
      <PageHeader title={set.title} sub={<span>{set.dj ?? 'Unknown DJ'} · {fmtTime(set.duration_ms)} · {stats.confirmed} confirmed · {stats.likely} likely · {stats.possible} to review · {stats.unknown} unknown regions</span>}
        actions={<>
          <button className="btn" disabled={!!running} onClick={() => rescan('deep')}><RefreshCw size={14} />Deep rescan</button>
          <button className="btn" disabled={!!running} onClick={() => rescan('hunter')}><RefreshCw size={14} />Hunter</button>
          <AddToPlaylist setId={id} label="Set → playlist" />
          <details className="relative">
            <summary className="btn cursor-pointer list-none"><Download size={14} />Export</summary>
            <div className="absolute right-0 z-20 mt-1 w-40 rounded-md border border-line bg-panel p-1 shadow-xl">
              {EXPORTS.map(f => <a key={f} className="block rounded px-2 py-1 text-sm hover:bg-panel2" href={api.exportUrl(id, f)}>{f === 'soundiiz' ? 'Soundiiz TXT' : f === 'youtube' ? 'YouTube timestamps' : f.toUpperCase()}</a>)}
            </div>
          </details>
        </>} />
      <ErrorBox error={error ?? rowsErr} />
      {set.latest_job && set.latest_job.status !== 'completed' && <div className="card mb-4 p-4"><JobProgress job={set.latest_job} onChange={reloadSet} /></div>}
      {set.duration_ms && <Player ref={player} setId={id} durationMs={set.duration_ms} rows={rows ?? []} scan={scanning ? scanMap?.windows : null} />}
      <div className="my-3 flex flex-wrap items-center gap-3">
        <input className="input !w-72" placeholder="Filter artist / title / label" value={filter} onChange={e => setFilter(e.target.value)} />
        <label className="flex items-center gap-1.5 text-sm text-mute"><input type="checkbox" checked={showPossible} onChange={e => setShowPossible(e.target.checked)} /> show candidates to review</label>
        <AddManual setId={id} onDone={reload} defaultStart={0} />
      </div>
      <div className="grid gap-4 lg:grid-cols-[1fr_380px]">
        <div className="card overflow-x-auto">
          <table className="dense w-full">
            <thead><tr><th className="w-8"></th><th>Time</th><th>Track</th><th className="hidden md:table-cell">Label</th><th className="hidden md:table-cell">Year</th><th>Status</th><th className="hidden sm:table-cell">Ev.</th></tr></thead>
            <tbody>
              {visible.map((r, i) => (
                <tr key={i} className={`cursor-pointer ${selected === r ? 'bg-panel2' : ''}`} onClick={() => setSelected(r)}>
                  <td><button className="text-mute hover:text-acid" aria-label="Play from here" onClick={e => { e.stopPropagation(); player.current?.seek(r.start_ms) }}><Play size={14} /></button></td>
                  <td className="font-mono whitespace-nowrap">{fmtTime(r.start_ms)}</td>
                  <td>{r.kind === 'unknown' ? <span className="font-mono text-mute">ID — ID <span className="text-xs">({fmtTime(r.end_ms - r.start_ms)})</span></span> :
                    <div><span className="font-semibold">{r.artist}</span> — {r.title}{r.version && <span className="text-mute"> ({r.version})</span>}</div>}</td>
                  <td className="hidden text-mute md:table-cell">{r.label ?? ''}</td>
                  <td className="hidden text-mute md:table-cell">{r.year ?? ''}</td>
                  <td><Badge status={r.status} /></td>
                  <td className="hidden font-mono text-mute sm:table-cell">{r.evidence}</td>
                </tr>
              ))}
              {visible.length === 0 && <tr><td colSpan={7} className="py-6 text-center text-mute">{running ? 'Scanning… results appear as passes complete.' : 'No results.'}</td></tr>}
            </tbody>
          </table>
        </div>
        <aside>{selected && <Detail row={selected} player={player} onChange={reload} />}</aside>
      </div>
    </div>
  )
}

function Detail({ row, player, onChange }: { row: Row; player: React.RefObject<PlayerHandle | null>; onChange: () => void }) {
  const [ev] = usePoll<Evidence | null>(() => (row.occurrence_id ? api.evidence(row.occurrence_id) : Promise.resolve(null)), [row.occurrence_id])
  const [edit, setEdit] = useState(false)
  const [a, setA] = useState(row.artist), [t, setT] = useState(row.title), [v, setV] = useState(row.version ?? '')
  const [err, setErr] = useState<unknown>()
  const act = async (body: Parameters<typeof api.correct>[1]) => {
    try { await api.correct(row.occurrence_id!, body); setEdit(false); onChange() } catch (e) { setErr(e) }
  }
  if (row.kind === 'unknown') return (
    <div className="card space-y-3 p-4">
      <div className="label">Unknown region</div>
      <div className="font-mono">{fmtTime(row.start_ms)} – {fmtTime(row.end_ms)}</div>
      <div className="text-sm text-mute">{row.explanation}. Unknown does not mean unreleased.</div>
      <div className="flex gap-2">
        <button className="btn" onClick={() => player.current?.loop(row.start_ms, Math.min(row.end_ms, row.start_ms + 20000))}>Loop 20 s</button>
        {row.unknown_id && <button className="btn" onClick={async () => { await api.rescanUnknown(row.unknown_id!); onChange() }}><RefreshCw size={14} />Rescan region</button>}
      </div>
      <AddManual setId="" onDone={onChange} defaultStart={row.start_ms} defaultEnd={row.end_ms} region />
    </div>
  )
  return (
    <div className="card space-y-3 p-4">
      <div className="flex items-start justify-between">
        <div><div className="text-lg font-bold leading-tight">{row.title}{row.version && <span className="text-mute"> ({row.version})</span>}</div><div>{row.artist}</div></div>
        <Badge status={row.status} />
      </div>
      {row.version_note && <div className="text-xs text-warn">Track identified — {row.version_note}</div>}
      <div className="grid grid-cols-2 gap-1 text-xs">
        <span className="text-mute">Estimated</span><span className="font-mono">{fmtTime(row.start_ms)} – {fmtTime(row.end_ms)}</span>
        <span className="text-mute">Evidence span</span><span className="font-mono">{fmtTime(row.first_evidence_ms)} – {fmtTime(row.last_evidence_ms)}</span>
        <span className="text-mute">Label / Year</span><span>{row.label ?? 'N/A'} / {row.year ?? 'N/A'}</span>
        <span className="text-mute">ISRC</span><span className="font-mono">{row.isrc ?? 'N/A'}</span>
      </div>
      <div className="text-xs text-mute">{row.explanation}</div>
      {ev && (
        <div>
          <div className="label mb-1">Evidence windows</div>
          <div className="max-h-48 space-y-0.5 overflow-auto font-mono text-xs">
            {ev.evidence.map(e => (
              <button key={e.id} className="flex w-full justify-between rounded px-1 hover:bg-panel2" onClick={() => player.current?.seek(e.window_start_ms)}>
                <span>{fmtTime(e.window_start_ms)} {e.provider}{e.transform !== 'none' ? ` ${e.transform}` : ''}</span>
                <span className="text-mute">{e.strength} · score {e.score ?? '—'}{e.track_offset_ms != null ? ` · @${fmtTime(e.track_offset_ms)}` : ''}</span>
              </button>
            ))}
          </div>
          {ev.occurrence.alternatives.length > 0 && <div className="mt-2 text-xs"><div className="label">Alternatives</div>{ev.occurrence.alternatives.map((x, i) => <div key={i}>{x.artist} — {x.title} <span className="text-mute">({x.status})</span></div>)}</div>}
        </div>
      )}
      {row.recording_id && <Links rid={row.recording_id} onChange={onChange} />}
      {!edit ? (
        <div className="flex flex-wrap gap-2">
          <button className="btn" onClick={() => act({ action: 'confirm' })}><Check size={14} />Confirm</button>
          <button className="btn" onClick={() => setEdit(true)}><Pencil size={14} />Edit</button>
          <button className="btn" onClick={() => act({ action: 'reject' })}><X size={14} />Reject</button>
          {!ev?.occurrence.version_verified && <button className="btn btn-ghost text-xs" onClick={() => act({ action: 'confirm', version_verified: true })}>Version verified</button>}
        </div>
      ) : (
        <div className="space-y-2">
          <input className="input" value={a} onChange={e => setA(e.target.value)} placeholder="Artist" />
          <input className="input" value={t} onChange={e => setT(e.target.value)} placeholder="Title" />
          <input className="input" value={v} onChange={e => setV(e.target.value)} placeholder="Version (e.g. Extended Mix)" />
          <div className="flex gap-2"><button className="btn btn-primary" onClick={() => act({ action: 'edit', artist: a, title: t, version: v || null })}>Save</button><button className="btn" onClick={() => setEdit(false)}>Cancel</button></div>
        </div>
      )}
      <ErrorBox error={err} />
    </div>
  )
}

function AddManual({ setId, onDone, defaultStart, defaultEnd, region }: { setId: string; onDone: () => void; defaultStart: number; defaultEnd?: number; region?: boolean }) {
  const params = useParams()
  const sid = setId || params.id || ''
  const [open, setOpen] = useState(false)
  const [a, setA] = useState(''), [t, setT] = useState(''), [v, setV] = useState('')
  const [s, setS] = useState(fmtTime(defaultStart)), [e, setE] = useState(fmtTime(defaultEnd ?? defaultStart + 180000))
  const [err, setErr] = useState<unknown>()
  const parse = (x: string) => x.split(':').map(Number).reduce((acc, n) => acc * 60 + n, 0) * 1000
  if (!open) return <button className={region ? 'btn w-full' : 'btn btn-ghost'} onClick={() => setOpen(true)}><Plus size={14} />{region ? 'I know this track' : 'Add track manually'}</button>
  return (
    <div className="card w-full space-y-2 p-3">
      <div className="grid grid-cols-2 gap-2"><input className="input" value={s} onChange={x => setS(x.target.value)} placeholder="start mm:ss" /><input className="input" value={e} onChange={x => setE(x.target.value)} placeholder="end mm:ss" /></div>
      <input className="input" value={a} onChange={x => setA(x.target.value)} placeholder="Artist" />
      <input className="input" value={t} onChange={x => setT(x.target.value)} placeholder="Title" />
      <input className="input" value={v} onChange={x => setV(x.target.value)} placeholder="Version (optional)" />
      <div className="flex gap-2">
        <button className="btn btn-primary" disabled={!a || !t} onClick={async () => { try { await api.addManual(sid, { start_ms: parse(s), end_ms: parse(e), artist: a, title: t, version: v || null }); setOpen(false); onDone() } catch (x) { setErr(x) } }}>Save</button>
        <button className="btn" onClick={() => setOpen(false)}>Cancel</button>
      </div>
      <ErrorBox error={err} />
    </div>
  )
}

function Links({ rid, onChange }: { rid: string; onChange: () => void }) {
  const [links] = usePoll(() => plApi.links(rid), [rid])
  const [msg, setMsg] = useState<string>()
  return (
    <div>
      <div className="label mb-1">Listen / buy</div>
      <div className="flex flex-wrap gap-1">
        {links && Object.entries(links).map(([k, l]) => (
          <a key={k} href={l.url} target="_blank" rel="noreferrer noopener" title={l.type === 'search' ? 'Search link (not a verified match)' : 'Verified link'}
            className={`rounded border px-1.5 py-0.5 text-[11px] ${l.type === 'verified' ? 'border-ok/50 text-ok' : 'border-line text-mute hover:text-text'}`}>
            {k.replace('_', ' ')}{l.type === 'search' ? ' ⌕' : ' ✓'}</a>
        ))}
      </div>
      <button className="btn btn-ghost mt-1 !px-0 text-xs" onClick={async () => {
        try { const r = await plApi.enrich(rid); setMsg(r.matched ? `MusicBrainz: updated ${r.updated?.join(', ') || 'nothing new'}` : r.message); onChange() } catch (e) { setMsg(String((e as Error).message)) }
      }}>Enrich metadata (MusicBrainz)</button>
      {msg && <div className="text-xs text-mute">{msg}</div>}
    </div>
  )
}
