import { useState } from 'react'
import { FolderSearch } from 'lucide-react'
import { api, fmtTime, plApi } from '../api/client'
import { Empty, ErrorBox, PageHeader, usePoll } from '../components/ui'

export default function Library() {
  const [q, setQ] = useState('')
  const [lib, error, reload] = usePoll(() => api.library(q || undefined), [q])
  const [paths, setPaths] = useState('')
  const [busy, setBusy] = useState(false)
  const [res, setRes] = useState<string>()
  const [err, setErr] = useState<unknown>()
  const [fp, setFp] = useState(false)
  const run = async () => {
    setBusy(true); setErr(undefined); setRes(undefined)
    try {
      const r = await api.indexLibrary(paths.split('\n').map(s => s.trim()).filter(Boolean))
      setRes(`Added ${r.added}, already indexed ${r.skipped}, failed ${r.failed}${r.errors.length ? ': ' + r.errors.slice(0, 3).join('; ') : ''}`)
      reload()
    } catch (e) { setErr(e) } finally { setBusy(false) }
  }
  return (
    <div>
      <PageHeader title="Music Library" sub={`Your own files, fingerprinted locally. They are only read, never modified. ${lib ? `${lib.total} tracks indexed.` : ''}`} />
      <div className="card mb-5 space-y-2 p-4">
        <div className="label">Index folders or files (one path per line, on the machine running the server)</div>
        <textarea className="input h-20 font-mono" value={paths} onChange={e => setPaths(e.target.value)} placeholder="/Users/me/Music/DJ" />
        <div className="flex items-center gap-3"><button className="btn btn-primary" disabled={busy || !paths.trim()} onClick={run}><FolderSearch size={14} />{busy ? 'Indexing…' : 'Index'}</button>{res && <span className="text-sm text-ok">{res}</span>}</div>
        <ErrorBox error={err} />
      </div>
      <div className="card mb-5 space-y-2 p-4">
        <div className="label">Import a list: Rekordbox XML export, M3U/M3U8 or CSV (read-only; Rekordbox's database is never modified)</div>
        <div className="flex flex-wrap items-center gap-3">
          <input type="file" accept=".xml,.m3u,.m3u8,.csv" onChange={async e => {
            const f = e.target.files?.[0]; if (!f) return
            setErr(undefined)
            try { const r = await plApi.importList(f, fp); setRes(`List: added ${r.added}/${r.total}, already present ${r.skipped}, fingerprinted ${r.fingerprinted}`); reload() } catch (x) { setErr(x) }
          }} />
          <label className="flex items-center gap-1.5 text-sm text-mute"><input type="checkbox" checked={fp} onChange={e => setFp(e.target.checked)} />also fingerprint files that exist on disk</label>
        </div>
      </div>
      <div className="mb-2"><input className="input !w-64" placeholder="Search library" value={q} onChange={e => setQ(e.target.value)} /></div>
      <ErrorBox error={error} />
      {lib && lib.items.length === 0 && <Empty>Library empty.</Empty>}
      {lib && lib.items.length > 0 && (
        <div className="card overflow-x-auto"><table className="dense w-full">
          <thead><tr><th>Artist</th><th>Title</th><th>Label</th><th>Year</th><th>BPM</th><th>Key</th><th>Length</th></tr></thead>
          <tbody>{lib.items.map(e => (
            <tr key={e.id} title={e.path}><td className="font-semibold">{e.artist ?? '—'}</td><td>{e.title}{e.version && <span className="text-mute"> ({e.version})</span>}</td>
              <td className="text-mute">{e.label ?? ''}</td><td className="text-mute">{e.year ?? ''}</td><td className="font-mono">{e.bpm ?? ''}</td><td className="font-mono">{e.key ?? ''}</td><td className="font-mono">{fmtTime(e.duration_ms)}</td></tr>
          ))}</tbody>
        </table></div>
      )}
    </div>
  )
}
