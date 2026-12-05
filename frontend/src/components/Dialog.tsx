import { useEffect, useRef, useState } from 'react'

/** In-app replacements for window.confirm / window.prompt.
 * Native JS dialogs are silently suppressed by WKWebView (macOS Tauri), so they must not be used. */
type Req = { kind: 'confirm' | 'prompt'; message: string; okLabel?: string; resolve: (v: string | boolean | null) => void }
let push: ((r: Req) => void) | null = null

export function askConfirm(message: string, okLabel = 'OK'): Promise<boolean> {
  return new Promise(resolve => {
    if (!push) return resolve(false)
    push({ kind: 'confirm', message, okLabel, resolve: v => resolve(v === true) })
  })
}

export function askText(message: string): Promise<string | null> {
  return new Promise(resolve => {
    if (!push) return resolve(null)
    push({ kind: 'prompt', message, resolve: v => resolve(typeof v === 'string' && v.trim() ? v.trim() : null) })
  })
}

export function DialogHost() {
  const [req, setReq] = useState<Req | null>(null)
  const [text, setText] = useState('')
  const input = useRef<HTMLInputElement>(null)
  useEffect(() => { push = r => { setText(''); setReq(r) }; return () => { push = null } }, [])
  useEffect(() => { if (req?.kind === 'prompt') input.current?.focus() }, [req])
  if (!req) return null
  const close = (v: string | boolean | null) => { req.resolve(v); setReq(null) }
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" role="dialog" aria-modal="true"
      onKeyDown={e => { if (e.key === 'Escape') close(req.kind === 'confirm' ? false : null) }}>
      <form className="card w-full max-w-md space-y-4 p-5" onSubmit={e => { e.preventDefault(); close(req.kind === 'confirm' ? true : text) }}>
        <div className="whitespace-pre-line text-sm">{req.message}</div>
        {req.kind === 'prompt' && <input ref={input} className="input" value={text} onChange={e => setText(e.target.value)} maxLength={200} />}
        <div className="flex justify-end gap-2">
          <button type="button" className="btn btn-ghost" onClick={() => close(req.kind === 'confirm' ? false : null)}>Cancel</button>
          <button type="submit" className="btn btn-primary" autoFocus={req.kind === 'confirm'} disabled={req.kind === 'prompt' && !text.trim()}>{req.okLabel ?? 'OK'}</button>
        </div>
      </form>
    </div>
  )
}
