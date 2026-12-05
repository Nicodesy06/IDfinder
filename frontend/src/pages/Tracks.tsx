import { useRef, useState } from 'react'
import { useVirtualizer } from '@tanstack/react-virtual'
import { api } from '../api/client'
import { Empty, ErrorBox, PageHeader, usePoll } from '../components/ui'

export default function Tracks() {
  const [q, setQ] = useState('')
  const [tracks, error] = usePoll(() => api.tracks(q || undefined), [q])
  const parent = useRef<HTMLDivElement>(null)
  const rows = tracks ?? []
  const v = useVirtualizer({ count: rows.length, getScrollElement: () => parent.current, estimateSize: () => 36, overscan: 20 })
  return (
    <div>
      <PageHeader title="All Tracks" sub="Global Discovery Library — counts refer only to sets analysed here."
        actions={<input className="input !w-64" placeholder="Search" value={q} onChange={e => setQ(e.target.value)} />} />
      <ErrorBox error={error} />
      {tracks && rows.length === 0 && <Empty>No identified tracks yet.</Empty>}
      {rows.length > 0 && (
        <div className="card">
          <div className="grid grid-cols-[2fr_2fr_1fr_60px_60px_60px_90px] gap-2 border-b border-line px-3 py-2 label">
            <span>Artist</span><span>Title</span><span>Label</span><span>Year</span><span>Plays</span><span>DJs</span><span>Library</span>
          </div>
          <div ref={parent} className="h-[65vh] overflow-auto">
            <div style={{ height: v.getTotalSize(), position: 'relative' }}>
              {v.getVirtualItems().map(it => {
                const t = rows[it.index]
                return (
                  <div key={t.id} className="absolute left-0 grid w-full grid-cols-[2fr_2fr_1fr_60px_60px_60px_90px] items-center gap-2 border-b border-line/60 px-3 text-sm hover:bg-panel2"
                    style={{ top: it.start, height: it.size }}>
                    <span className="truncate font-semibold">{t.artist}</span>
                    <span className="truncate">{t.title}{t.version && <span className="text-mute"> ({t.version})</span>}</span>
                    <span className="truncate text-mute">{t.label ?? ''}</span>
                    <span className="text-mute">{t.year ?? ''}</span>
                    <span className="font-mono">{t.plays}</span>
                    <span className="font-mono">{t.djs}</span>
                    <span className={`text-xs ${t.owned ? 'text-ok' : 'text-acid'}`}>{t.owned ? 'owned' : 'new discovery'}</span>
                  </div>
                )
              })}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
