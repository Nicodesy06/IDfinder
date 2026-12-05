import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from 'react'
import WaveSurfer from 'wavesurfer.js'
import { Pause, Play, Repeat, SkipBack, SkipForward, Volume2 } from 'lucide-react'
import { api, fmtTime, mediaUrl, type Row, type ScanWin } from '../api/client'

export interface PlayerHandle { seek: (ms: number, play?: boolean) => void; loop: (a: number, b: number) => void }

const COLORS: Record<string, string> = { confirmed: '#3ddc84', likely: '#5aa9ff', manual: '#d4ff3a', possible: '#ffb020', conflict: '#ff4d4f', unknown: '#3a3a40' }

/** Streams audio through HTTP Range (media element) and draws precomputed peaks: never decodes the set in the browser. */
export const Player = forwardRef<PlayerHandle, { setId: string; durationMs: number; rows: Row[]; scan?: ScanWin[] | null }>(function Player({ setId, durationMs, rows, scan }, ref) {
  const el = useRef<HTMLDivElement>(null)
  const ws = useRef<WaveSurfer | null>(null)
  const audio = useRef<HTMLAudioElement | null>(null)
  const [playing, setPlaying] = useState(false)
  const [t, setT] = useState(0)
  const [rate, setRate] = useState(1)
  const [vol, setVol] = useState(0.9)
  const [loopAB, setLoopAB] = useState<[number, number] | null>(null)
  const loopRef = useRef<[number, number] | null>(null)
  loopRef.current = loopAB

  useEffect(() => {
    let destroyed = false
    const a = new Audio()
    a.preload = 'metadata'
    a.src = mediaUrl(`/api/v1/sets/${setId}/audio`)
    audio.current = a
    a.ontimeupdate = () => {
      setT(a.currentTime * 1000)
      const l = loopRef.current
      if (l && a.currentTime * 1000 >= l[1]) a.currentTime = l[0] / 1000
    }
    a.onplay = () => setPlaying(true)
    a.onpause = () => setPlaying(false)
    api.peaks(setId, 4000).then(p => {
      if (destroyed || !el.current) return
      ws.current = WaveSurfer.create({
        container: el.current, media: a, peaks: [p.peaks], duration: durationMs / 1000, height: 64,
        waveColor: '#4a4a52', progressColor: '#d4ff3a', cursorColor: '#ffffff', barWidth: 2, barGap: 1, normalize: true,
      })
    }).catch(() => { /* waveform optional */ })
    return () => { destroyed = true; a.pause(); ws.current?.destroy(); ws.current = null; a.src = '' }
  }, [setId, durationMs])

  useEffect(() => { if (audio.current) audio.current.playbackRate = rate }, [rate])
  useEffect(() => { if (audio.current) audio.current.volume = vol }, [vol])

  const seek = (ms: number, play = true) => {
    const a = audio.current
    if (!a) return
    a.currentTime = Math.max(0, ms / 1000)
    if (play) void a.play()
  }
  useImperativeHandle(ref, () => ({ seek, loop: (x, y) => { setLoopAB([x, y]); seek(x) } }))

  const marks = rows.filter(r => r.kind === 'track' || r.kind === 'unknown').map(r => r.start_ms).sort((x, y) => x - y)
  const jump = (dir: 1 | -1) => {
    const cur = t + (dir === 1 ? 1000 : -3000)
    const target = dir === 1 ? marks.find(m => m > cur) : [...marks].reverse().find(m => m < cur)
    if (target != null) seek(target)
  }

  return (
    <div className="card p-3">
      <div className="relative mb-1 h-2 w-full overflow-hidden rounded bg-panel2">
        {rows.map((r, i) => (
          <div key={i} title={`${fmtTime(r.start_ms)} ${r.kind === 'track' ? `${r.artist} - ${r.title}` : 'ID'}`}
            className="absolute top-0 h-full cursor-pointer border-r border-ink"
            style={{ left: `${(r.start_ms / durationMs) * 100}%`, width: `${Math.max(0.2, ((r.end_ms - r.start_ms) / durationMs) * 100)}%`, background: COLORS[r.kind === 'unknown' ? 'unknown' : r.status] ?? '#555', opacity: 0.85 }}
            onClick={() => seek(r.start_ms)} />
        ))}
      </div>
      <div ref={el} className="w-full" />
      {scan && scan.length > 0 && <ScanStrip windows={scan} durationMs={durationMs} onSeek={ms => seek(ms)} />}
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <button className="btn btn-ghost" onClick={() => jump(-1)} title="Previous track"><SkipBack size={16} /></button>
        <button className="btn btn-primary" onClick={() => (playing ? audio.current?.pause() : void audio.current?.play())} aria-label={playing ? 'Pause' : 'Play'}>
          {playing ? <Pause size={16} /> : <Play size={16} />}
        </button>
        <button className="btn btn-ghost" onClick={() => jump(1)} title="Next track"><SkipForward size={16} /></button>
        <span className="font-mono text-sm">{fmtTime(t)} <span className="text-mute">/ {fmtTime(durationMs)}</span></span>
        <button className={`btn btn-ghost ${loopAB ? 'text-acid' : ''}`} title="Loop A/B: set A then B at current position, click again to clear"
          onClick={() => {
            if (loopAB) setLoopAB(null)
            else setLoopAB([t, Math.min(durationMs, t + 15000)])
          }}><Repeat size={16} />{loopAB && <span className="font-mono text-xs">{fmtTime(loopAB[0])}–{fmtTime(loopAB[1])}</span>}</button>
        <select className="input !w-auto !py-1" value={rate} onChange={e => setRate(Number(e.target.value))} aria-label="Speed">
          {[0.75, 0.9, 1, 1.1, 1.25, 1.5].map(r => <option key={r} value={r}>{r}×</option>)}
        </select>
        <label className="ml-auto flex items-center gap-1 text-mute"><Volume2 size={14} />
          <input type="range" min={0} max={1} step={0.05} value={vol} onChange={e => setVol(Number(e.target.value))} className="accent-[#d4ff3a]" />
        </label>
      </div>
    </div>
  )
})

const SCAN_COLORS: Record<string, string> = { match: 'var(--color-ok)', no_match: '#5b5b66', error: 'var(--color-bad, #ff5c5c)', skipped: '#3a3a40' }

/** Where the analysis has looked so far (real windows of the running job): green = match, grey = no match,
 * outlined = still queued. */
function ScanStrip({ windows, durationMs, onSeek }: { windows: ScanWin[]; durationMs: number; onSeek: (ms: number) => void }) {
  const done = windows.filter(w => w[2] !== 'pending')
  const pending = windows.filter(w => w[2] === 'pending')
  return (
    <div className="mt-1">
      <div className="relative h-2.5 w-full overflow-hidden rounded bg-panel2" title="Analysis progress">
        {pending.map((w, i) => (
          <div key={`p${i}`} className="absolute top-0 h-full border-x border-line/70"
            style={{ left: `${(w[0] / durationMs) * 100}%`, width: `${Math.max(0.15, (w[1] / durationMs) * 100)}%` }} />
        ))}
        {done.map((w, i) => (
          <div key={`d${i}`} className="absolute top-0 h-full cursor-pointer" title={`${fmtTime(w[0])} · ${w[2].replace('_', ' ')}`}
            onClick={() => onSeek(w[0])}
            style={{ left: `${(w[0] / durationMs) * 100}%`, width: `${Math.max(0.15, (w[1] / durationMs) * 100)}%`, background: SCAN_COLORS[w[2]] }} />
        ))}
      </div>
      <div className="mt-0.5 flex gap-3 font-mono text-[10px] text-mute">
        <span><i className="mr-1 inline-block h-2 w-2 rounded-sm" style={{ background: 'var(--color-ok)' }} />match</span>
        <span><i className="mr-1 inline-block h-2 w-2 rounded-sm" style={{ background: '#5b5b66' }} />no match</span>
        <span><i className="mr-1 inline-block h-2 w-2 rounded-sm border border-line" />queued</span>
        <span className="ml-auto">{done.length}/{windows.length} windows analysed</span>
      </div>
    </div>
  )
}
