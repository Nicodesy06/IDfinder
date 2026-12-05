import { useMemo, useRef, useState } from 'react'
import { useVirtualizer } from '@tanstack/react-virtual'
import { Ban, Star } from 'lucide-react'
import { api, plApi } from '../api/client'
import { AddToPlaylist } from '../components/AddToPlaylist'
import { Empty, ErrorBox, PageHeader, usePoll } from '../components/ui'

const LIB: Record<string, string> = { owned: 'text-ok', new_discovery: 'text-acid', different_version: 'text-info', prepool: 'text-mute line-through', reviewed: 'text-mute' }
const COLS = 'grid-cols-[28px_2fr_2fr_1fr_50px_50px_50px_110px_60px]'

export default function Tracks() {
  const [q, setQ] = useState('')
  const [libFilter, setLibFilter] = useState('')
  const [tracks, error, reload] = usePoll(() => api.tracks(q || undefined), [q])
  const [sel, setSel] = useState<Set<string>>(new Set())
  const parent = useRef<HTMLDivElement>(null)
  const rows = useMemo(() => (tracks ?? []).filter(t => !libFilter || t.library_status === libFilter), [tracks, libFilter])
  const v = useVirtualizer({ count: rows.length, getScrollElement: () => parent.current, estimateSize: () => 36, overscan: 20 })
  const toggle = (id: string) => setSel(s => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n })
  return (
    <div>
      <PageHeader title="All Tracks" sub="Global Discovery Library — counts refer only to sets analysed here."
        actions={<>
          <select className="input !w-auto" value={libFilter} onChange={e => setLibFilter(e.target.value)}>
            <option value="">All</option><option value="new_discovery">New discoveries</option><option value="owned">Already owned</option>
            <option value="different_version">Different version owned</option><option value="prepool">Pre-Pool</option>
          </select>
          <input className="input !w-56" placeholder="Search" value={q} onChange={e => setQ(e.target.value)} />
          <AddToPlaylist recordingIds={[...sel]} label={`Add ${sel.size || ''} to playlist`} />
        </>} />
      <ErrorBox error={error} />
      {tracks && rows.length === 0 && <Empty>No identified tracks yet.</Empty>}
      {rows.length > 0 && (
        <div className="card overflow-x-auto">
          <div className="min-w-[820px]">
            <div className={`grid ${COLS} gap-2 border-b border-line px-3 py-2 label`}>
              <input type="checkbox" aria-label="Select all" checked={sel.size === rows.length} onChange={e => setSel(e.target.checked ? new Set(rows.map(r => r.id)) : new Set())} />
              <span>Artist</span><span>Title</span><span>Label</span><span>Year</span><span>Plays</span><span>DJs</span><span>Library</span><span></span>
            </div>
            <div ref={parent} className="h-[65vh] overflow-auto">
              <div style={{ height: v.getTotalSize(), position: 'relative' }}>
                {v.getVirtualItems().map(it => {
                  const t = rows[it.index]
                  return (
                    <div key={t.id} className={`absolute left-0 grid w-full ${COLS} items-center gap-2 border-b border-line/60 px-3 text-sm hover:bg-panel2`} style={{ top: it.start, height: it.size }}>
                      <input type="checkbox" checked={sel.has(t.id)} onChange={() => toggle(t.id)} aria-label="Select" />
                      <span className="truncate font-semibold">{t.artist}</span>
                      <span className="truncate">{t.title}{t.version && <span className="text-mute"> ({t.version})</span>}</span>
                      <span className="truncate text-mute">{t.label ?? ''}</span>
                      <span className="text-mute">{t.year ?? ''}</span>
                      <span className="font-mono">{t.plays}</span>
                      <span className="font-mono">{t.djs}</span>
                      <span className={`text-xs ${LIB[t.library_status ?? ''] ?? ''}`}>{(t.library_status ?? '').replace('_', ' ')}</span>
                      <span className="flex">
                        <button className={`btn btn-ghost !px-1 ${t.favorite ? 'text-acid' : ''}`} title="Favorite" onClick={async () => { await plApi.patchTrack(t.id, { favorite: !t.favorite }); reload() }}><Star size={14} /></button>
                        <button className={`btn btn-ghost !px-1 ${t.prepool ? 'text-bad' : ''}`} title="Pre-Pool (hide from discoveries, non-destructive)" onClick={async () => { await plApi.patchTrack(t.id, { prepool: !t.prepool }); reload() }}><Ban size={14} /></button>
                      </span>
                    </div>
                  )
                })}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
