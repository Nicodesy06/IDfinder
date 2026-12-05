import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'

const STATUS: Record<string, string> = {
  confirmed: 'bg-ok/15 text-ok border-ok/40',
  likely: 'bg-info/15 text-info border-info/40',
  possible: 'bg-warn/15 text-warn border-warn/40',
  conflict: 'bg-bad/15 text-bad border-bad/40',
  manual: 'bg-acid/15 text-acid border-acid/40',
  unknown: 'bg-panel2 text-mute border-line',
  completed: 'bg-ok/15 text-ok border-ok/40',
  running: 'bg-info/15 text-info border-info/40',
  queued: 'bg-panel2 text-text border-line',
  paused: 'bg-warn/15 text-warn border-warn/40',
  rate_limited: 'bg-warn/15 text-warn border-warn/40',
  failed: 'bg-bad/15 text-bad border-bad/40',
  cancelled: 'bg-panel2 text-mute border-line',
  ready: 'bg-ok/15 text-ok border-ok/40',
  experimental: 'bg-warn/15 text-warn border-warn/40',
  empty: 'bg-panel2 text-mute border-line',
  not_installed: 'bg-panel2 text-mute border-line',
  disabled: 'bg-panel2 text-mute border-line',
}

export function Badge({ status, children }: { status: string; children?: ReactNode }) {
  return (
    <span className={`inline-flex items-center rounded border px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wider ${STATUS[status] ?? STATUS.unknown}`}>
      {children ?? status.replace('_', ' ')}
    </span>
  )
}

export function PageHeader({ title, sub, actions }: { title: string; sub?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3 border-b border-line pb-4">
      <div>
        <h1 className="h1">{title}</h1>
        {sub && <div className="mt-1 text-sm text-mute">{sub}</div>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  )
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="rounded-lg border border-dashed border-line p-8 text-center text-sm text-mute">{children}</div>
}

export function ErrorBox({ error }: { error: unknown }) {
  if (!error) return null
  return <div className="rounded-md border border-bad/40 bg-bad/10 px-3 py-2 text-sm text-bad">{String((error as Error).message ?? error)}</div>
}

export function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: string }) {
  return (
    <div className="card p-4">
      <div className="label">{label}</div>
      <div className="mt-1 font-mono text-2xl font-bold">{value}</div>
      {hint && <div className="mt-0.5 text-xs text-mute">{hint}</div>}
    </div>
  )
}

/** Poll a loader every `ms` (0 = once). Returns [data, error, reload]. */
export function usePoll<T>(loader: () => Promise<T>, deps: unknown[], ms = 0): [T | undefined, unknown, () => void] {
  const [data, setData] = useState<T>()
  const [error, setError] = useState<unknown>()
  const [tick, setTick] = useState(0)
  useEffect(() => {
    let alive = true
    const run = () => loader().then(d => { if (alive) { setData(d); setError(undefined) } }).catch(e => alive && setError(e))
    run()
    const t = ms ? setInterval(run, ms) : undefined
    return () => { alive = false; if (t) clearInterval(t) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick])
  return [data, error, () => setTick(x => x + 1)]
}
