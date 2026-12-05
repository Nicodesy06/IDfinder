import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ChevronDown, FileAudio, Link2, Upload } from 'lucide-react'
import { api } from '../api/client'
import { ErrorBox, PageHeader, usePoll } from '../components/ui'

const MODES = [
  { id: 'fast', name: 'Fast', desc: 'Coarse pass only. Quick overview.' },
  { id: 'deep', name: 'Deep', desc: 'Coarse + adaptive gap scan + transition refine.' },
  { id: 'hunter', name: 'Hunter', desc: 'Deep + pitch/tempo & channel recovery, hidden-track recheck.' },
]

export default function NewScan() {
  const nav = useNavigate()
  const [files, setFiles] = useState<File[]>([])
  const [urls, setUrls] = useState('')
  const [mode, setMode] = useState('deep')
  const [title, setTitle] = useState('')
  const [dj, setDj] = useState('')
  const [adv, setAdv] = useState(false)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<unknown>()
  const [notes, setNotes] = useState<string[]>([])
  const [drag, setDrag] = useState(false)
  const [status] = usePoll(() => api.status(), [])
  const noProvider = status && status.enabled_providers.length === 0
  const emptyLib = status && status.library_tracks === 0 && status.enabled_providers.length === 1

  const start = async () => {
    setError(undefined); setNotes([])
    try {
      const msgs: string[] = []
      for (const line of urls.split(/\s+/).filter(Boolean)) {
        setBusy(`Saving link ${line}`)
        const r = await api.importUrl(line)
        msgs.push(`${r.platform}: ${r.canonical_url} — ${r.message ?? 'already known'}`)
      }
      let lastSet: string | null = null
      for (const [i, f] of files.entries()) {
        setBusy(`Uploading ${i + 1}/${files.length}: ${f.name}`)
        const r = await api.upload(f, mode, files.length === 1 ? title || undefined : undefined, dj || undefined)
        lastSet = r.set_id
      }
      setNotes(msgs)
      if (files.length) nav(files.length === 1 && lastSet ? `/sets/${lastSet}` : '/queue')
    } catch (e) { setError(e) } finally { setBusy(null) }
  }

  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader title="New Scan" sub="Drop DJ set files or paste links. Files are analysed locally." />
      {noProvider && <ErrorBox error={new Error('No recognition provider is enabled. Open Settings.')} />}
      {emptyLib && <div className="mb-4 rounded-md border border-warn/40 bg-warn/10 px-3 py-2 text-sm text-warn">Your local fingerprint catalog is empty: index your music library first (Music Library page), otherwise every region will stay Unknown.</div>}
      <label onDragOver={e => { e.preventDefault(); setDrag(true) }} onDragLeave={() => setDrag(false)}
        onDrop={e => { e.preventDefault(); setDrag(false); setFiles(f => [...f, ...Array.from(e.dataTransfer.files)]) }}
        className={`flex cursor-pointer flex-col items-center justify-center gap-2 rounded-lg border-2 border-dashed p-10 text-center transition ${drag ? 'border-acid bg-acid/5' : 'border-line hover:border-mute'}`}>
        <Upload className="text-acid" />
        <div className="font-semibold">Drop audio files here or click to browse</div>
        <div className="text-xs text-mute">MP3 · WAV · FLAC · M4A · AAC · AIFF · OGG · OPUS — long sets supported</div>
        <input type="file" multiple accept="audio/*,.flac,.aiff,.aif,.opus" className="hidden" onChange={e => setFiles(f => [...f, ...Array.from(e.target.files ?? [])])} />
      </label>
      {files.length > 0 && (
        <ul className="mt-3 space-y-1">
          {files.map((f, i) => (
            <li key={i} className="flex items-center gap-2 text-sm"><FileAudio size={14} className="text-mute" />{f.name}
              <span className="text-xs text-mute">{(f.size / 1e6).toFixed(1)} MB</span>
              <button className="ml-auto text-xs text-mute hover:text-bad" onClick={() => setFiles(fs => fs.filter((_, j) => j !== i))}>remove</button></li>
          ))}
        </ul>
      )}
      <div className="mt-6">
        <div className="label mb-1 flex items-center gap-1"><Link2 size={12} /> Links (SoundCloud, YouTube, Mixcloud) — one per line</div>
        <textarea className="input h-20 font-mono" value={urls} onChange={e => setUrls(e.target.value)} placeholder="https://soundcloud.com/…" />
        <div className="mt-1 text-xs text-mute">Links are saved as sources with metadata. Audio is not downloaded automatically: attach the file you obtained legitimately (e.g. an official download enabled by the uploader).</div>
      </div>
      <div className="mt-6 grid gap-2 sm:grid-cols-3">
        {MODES.map(m => (
          <button key={m.id} onClick={() => setMode(m.id)} className={`card p-3 text-left ${mode === m.id ? '!border-acid' : ''}`}>
            <div className="font-black uppercase">{m.name}</div><div className="text-xs text-mute">{m.desc}</div>
          </button>
        ))}
      </div>
      <button className="mt-4 flex items-center gap-1 text-sm text-mute" onClick={() => setAdv(a => !a)}><ChevronDown size={14} className={adv ? 'rotate-180' : ''} /> Advanced</button>
      {adv && (
        <div className="mt-2 grid gap-2 sm:grid-cols-2">
          <input className="input" placeholder="Set title (single file)" value={title} onChange={e => setTitle(e.target.value)} />
          <input className="input" placeholder="DJ / artist" value={dj} onChange={e => setDj(e.target.value)} />
        </div>
      )}
      <div className="mt-6 flex items-center gap-3">
        <button className="btn btn-primary" disabled={!!busy || (!files.length && !urls.trim())} onClick={start}>Start</button>
        {busy && <span className="text-sm text-mute">{busy}</span>}
      </div>
      <div className="mt-3"><ErrorBox error={error} /></div>
      {notes.map((n, i) => <div key={i} className="mt-2 text-sm text-info">{n}</div>)}
    </div>
  )
}
