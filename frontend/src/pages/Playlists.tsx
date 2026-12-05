import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ArrowUp, Copy, Download, Snowflake, Trash2, X } from 'lucide-react'
import { fmtTime, plApi, type Rule } from '../api/client'
import { Badge, Empty, ErrorBox, PageHeader, usePoll } from '../components/ui'
import { YouTubePush } from '../components/YouTubePush'
import { askConfirm, askText } from '../components/Dialog'

const FMT = [['txt', 'TXT'], ['csv', 'CSV'], ['soundiiz', 'Soundiiz (200/block)'], ['m3u8', 'M3U8 (owned files)'], ['json', 'JSON']]

export function PlaylistsIndex({ smart }: { smart?: boolean }) {
  const nav = useNavigate()
  const [lists, error, reload] = usePoll(() => plApi.list(), [])
  const items = (lists ?? []).filter(l => (smart ? l.kind === 'smart' : l.kind === 'manual'))
  return (
    <div>
      <PageHeader title={smart ? 'Smart Collections' : 'Universal Playlists'}
        sub={smart ? 'Rule-based, always up to date. Freeze to get a static playlist.' : 'Platform-independent playlists (10,000+ items, unknown IDs included). Export to Soundiiz/CSV/M3U8.'}
        actions={<button className="btn btn-primary" onClick={async () => {
          const name = await askText(smart ? 'Collection name' : 'Playlist name')
          if (!name) return
          const p = await plApi.create(smart ? { name, kind: 'smart', rules: { op: 'and', rules: [{ field: 'status', cmp: 'in', value: ['confirmed', 'manual'] }] } } : { name })
          nav(`/${smart ? 'collections' : 'playlists'}/${p.id}`)
        }}>New</button>} />
      <ErrorBox error={error} />
      {lists && items.length === 0 && <Empty>Nothing yet.</Empty>}
      <div className="grid gap-2 md:grid-cols-2">
        {items.map(l => (
          <div key={l.id} className="card flex items-center justify-between p-3">
            <Link to={`/${smart ? 'collections' : 'playlists'}/${l.id}`} className="font-semibold hover:text-acid">{l.name}</Link>
            <div className="flex items-center gap-2 text-sm text-mute">{l.items != null && <span className="font-mono">{l.items} items</span>}
              <button className="btn btn-ghost" title="Delete (internal only)" onClick={async () => { if (await askConfirm(`Delete "${l.name}"? Only the internal playlist is removed.`, 'Delete')) { await plApi.remove(l.id); reload() } }}><Trash2 size={14} /></button></div>
          </div>
        ))}
      </div>
    </div>
  )
}

const FIELDS = ['status', 'label', 'artist', 'bpm', 'year', 'key', 'djs', 'plays', 'owned', 'prepool', 'favorite', 'extended', 'version', 'dj']
const CMPS = ['eq', 'ne', 'contains', 'gte', 'lte', 'between', 'in', 'exists']

function RuleEditor({ rule, onChange }: { rule: Rule; onChange: (r: Rule) => void }) {
  const rules = rule.rules ?? []
  const set = (i: number, r: Rule) => onChange({ ...rule, rules: rules.map((x, j) => (j === i ? r : x)) })
  const parse = (v: string, cmp: string): unknown => {
    if (cmp === 'between' || cmp === 'in') return v.split(',').map(x => (isNaN(Number(x)) ? x.trim() : Number(x)))
    if (v === 'true' || v === 'false') return v === 'true'
    return v !== '' && !isNaN(Number(v)) ? Number(v) : v
  }
  return (
    <div className="space-y-2">
      <div className="flex items-center gap-2 text-sm">Match
        <select className="input !w-auto !py-1" value={rule.op} onChange={e => onChange({ ...rule, op: e.target.value as 'and' | 'or' })}><option value="and">ALL</option><option value="or">ANY</option></select> of:</div>
      {rules.map((r, i) => {
        const neg = !!r.not
        const base = (r.not ?? r) as Rule
        const upd = (b: Rule, n = neg) => set(i, n ? { not: b } : b)
        return (
          <div key={i} className="flex flex-wrap items-center gap-2">
            <label className="flex items-center gap-1 text-xs text-mute"><input type="checkbox" checked={neg} onChange={e => upd(base, e.target.checked)} />NOT</label>
            <select className="input !w-auto !py-1" value={base.field} onChange={e => upd({ ...base, field: e.target.value })}>{FIELDS.map(f => <option key={f}>{f}</option>)}</select>
            <select className="input !w-auto !py-1" value={base.cmp} onChange={e => upd({ ...base, cmp: e.target.value })}>{CMPS.map(f => <option key={f}>{f}</option>)}</select>
            <input className="input !w-56 !py-1" defaultValue={Array.isArray(base.value) ? (base.value as unknown[]).join(',') : String(base.value ?? '')}
              onBlur={e => upd({ ...base, value: parse(e.target.value, base.cmp ?? 'eq') })} placeholder="value (a,b for between/in)" />
            <button className="btn btn-ghost" onClick={() => onChange({ ...rule, rules: rules.filter((_, j) => j !== i) })}><X size={14} /></button>
          </div>
        )
      })}
      <button className="btn btn-ghost text-sm" onClick={() => onChange({ ...rule, rules: [...rules, { field: 'bpm', cmp: 'between', value: [124, 126] }] })}>+ condition</button>
    </div>
  )
}

export function PlaylistDetail() {
  const { id = '' } = useParams()
  const nav = useNavigate()
  const [lists] = usePoll(() => plApi.list(), [id])
  const pl = lists?.find(l => l.id === id)
  const [page, setPage] = useState(0)
  const [data, error, reload] = usePoll(() => plApi.items(id, page * 500, 500), [id, page])
  const [prev, , reloadPrev] = usePoll(() => plApi.preview(id), [id, data?.total])
  const [rule, setRule] = useState<Rule | null>(null)
  const [err, setErr] = useState<unknown>()
  if (!pl) return <div className="text-mute">Loading…</div>
  const r = rule ?? pl.rules
  return (
    <div>
      <PageHeader title={pl.name} sub={prev && <span className="font-mono text-xs">{prev.total} items · {prev.tracks} tracks · {prev.unknown} unknown · {prev.duplicates} duplicates · {prev.owned} owned · {prev.possible_or_conflict} to review · {prev.soundiiz_blocks} Soundiiz block(s)</span>}
        actions={<>
          {pl.kind === 'manual' && <button className="btn" onClick={async () => { await plApi.dedupe(id); reload(); reloadPrev() }}><Copy size={14} />Remove duplicates</button>}
          {pl.kind === 'smart' && <button className="btn" onClick={async () => { const p = await plApi.freeze(id); nav(`/playlists/${p.id}`) }}><Snowflake size={14} />Freeze</button>}
          <details className="relative"><summary className="btn cursor-pointer list-none"><Download size={14} />Export</summary>
            <div className="absolute right-0 z-20 mt-1 w-52 rounded-md border border-line bg-panel p-1 shadow-xl">{FMT.map(([f, l]) => <a key={f} className="block rounded px-2 py-1 text-sm hover:bg-panel2" href={plApi.exportUrl(id, f)}>{l}</a>)}</div>
          </details>
        </>} />
      <ErrorBox error={error ?? err} />
      {pl.kind === 'manual' && <div className="mb-3"><YouTubePush playlistId={id} /></div>}
      {pl.kind === 'smart' && r && (
        <div className="card mb-4 p-4">
          <RuleEditor rule={r} onChange={setRule} />
          {rule && <button className="btn btn-primary mt-3" onClick={async () => { try { await plApi.patch(id, { rules: rule }); setRule(null); reload(); reloadPrev() } catch (e) { setErr(e) } }}>Save rules</button>}
        </div>
      )}
      <div className="card overflow-x-auto">
        <table className="dense w-full">
          <thead><tr><th>#</th><th>Track</th><th className="hidden md:table-cell">Label</th><th className="hidden md:table-cell">BPM</th><th>Status</th><th>Library</th><th className="hidden md:table-cell">Source</th>{pl.kind === 'manual' && <th></th>}</tr></thead>
          <tbody>
            {data?.items.map((it, idx) => (
              <tr key={it.id ?? it.recording_id ?? idx}>
                <td className="font-mono text-mute">{it.position}</td>
                <td>{it.kind === 'unknown' ? <span className="font-mono text-mute">ID — ID</span> : <><b>{it.artist}</b> — {it.title}{it.version && <span className="text-mute"> ({it.version})</span>}</>}</td>
                <td className="hidden text-mute md:table-cell">{it.label ?? ''}</td>
                <td className="hidden font-mono md:table-cell">{it.bpm ?? ''}</td>
                <td>{it.status ? <Badge status={it.status} /> : it.kind === 'unknown' ? <Badge status="unknown" /> : null}</td>
                <td className="text-xs">{it.library_status?.replace('_', ' ')}</td>
                <td className="hidden text-xs md:table-cell">{it.set_id ? <Link className="text-mute hover:text-acid" to={`/sets/${it.set_id}`}>set @ {fmtTime(it.timestamp_ms)}</Link> : ''}</td>
                {pl.kind === 'manual' && <td className="whitespace-nowrap">
                  {idx > 0 && it.id && <button className="btn btn-ghost" title="Move up" onClick={async () => { const prevItem = idx >= 2 ? data.items[idx - 2].id : null; await plApi.move(id, it.id!, prevItem); reload() }}><ArrowUp size={14} /></button>}
                  {it.id && <button className="btn btn-ghost" title="Remove" onClick={async () => { await plApi.removeItem(id, it.id!); reload(); reloadPrev() }}><X size={14} /></button>}
                </td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {data && data.total > 500 && (
        <div className="mt-3 flex items-center gap-2 text-sm">
          <button className="btn" disabled={page === 0} onClick={() => setPage(p => p - 1)}>Prev</button>
          <span className="font-mono">{page * 500 + 1}–{Math.min(data.total, (page + 1) * 500)} / {data.total}</span>
          <button className="btn" disabled={(page + 1) * 500 >= data.total} onClick={() => setPage(p => p + 1)}>Next</button>
        </div>
      )}
      <p className="mt-4 text-xs text-mute">Soundiiz free plan: one transfer at a time, max 200 selected tracks per transfer. Exports are split into blocks with a manifest; merging blocks on the platform is manual.</p>
    </div>
  )
}
