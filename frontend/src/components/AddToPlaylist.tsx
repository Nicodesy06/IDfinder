import { useState } from 'react'
import { ListPlus } from 'lucide-react'
import { plApi } from '../api/client'
import { usePoll } from './ui'
import { askText } from './Dialog'

/** Adds recordings or a whole set to an existing or new Universal Playlist. */
export function AddToPlaylist({ recordingIds, setId, label = 'Add to playlist' }: { recordingIds?: string[]; setId?: string; label?: string }) {
  const [open, setOpen] = useState(false)
  const [lists, , reload] = usePoll(() => (open ? plApi.list() : Promise.resolve([])), [open])
  const [msg, setMsg] = useState<string>()
  const add = async (pid: string) => {
    const r = await plApi.add(pid, { recording_ids: recordingIds, set_id: setId })
    setMsg(`Added ${r.added}${r.duplicates_skipped ? `, ${r.duplicates_skipped} duplicates skipped` : ''}`)
    setOpen(false)
  }
  return (
    <span className="relative inline-block">
      <button className="btn" disabled={!setId && !recordingIds?.length} onClick={() => setOpen(o => !o)}><ListPlus size={14} />{label}</button>
      {msg && <span className="ml-2 text-xs text-ok">{msg}</span>}
      {open && (
        <div className="absolute right-0 z-30 mt-1 w-64 rounded-md border border-line bg-panel p-1 shadow-xl">
          {(lists ?? []).filter(l => l.kind === 'manual').map(l => (
            <button key={l.id} className="block w-full truncate rounded px-2 py-1 text-left text-sm hover:bg-panel2" onClick={() => add(l.id)}>{l.name} <span className="text-mute">({l.items})</span></button>
          ))}
          <button className="block w-full rounded px-2 py-1 text-left text-sm text-acid hover:bg-panel2" onClick={async () => {
            const name = await askText('New playlist name')
            if (name) { const p = await plApi.create({ name }); reload(); await add(p.id) }
          }}>+ New playlist…</button>
        </div>
      )}
    </span>
  )
}
