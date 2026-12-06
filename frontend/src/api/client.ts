// Typed API client. Same-origin by default; desktop shell passes ?token=... once.
const params = new URLSearchParams(window.location.search)
const urlToken = params.get('token')
if (urlToken) {
  sessionStorage.setItem('djih_token', urlToken)
  params.delete('token')
  const q = params.toString()
  window.history.replaceState(null, '', window.location.pathname + (q ? `?${q}` : '') + window.location.hash)
}
const token = () => sessionStorage.getItem('djih_token')
const BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? ''

export class ApiError extends Error {
  code: string
  status: number
  constructor(status: number, code: string, message: string) {
    super(message)
    this.code = code
    this.status = status
  }
}

async function req<T>(method: string, path: string, body?: unknown, raw = false): Promise<T> {
  const headers: Record<string, string> = {}
  const t = token()
  if (t) headers['Authorization'] = `Bearer ${t}`
  let payload: BodyInit | undefined
  if (body instanceof FormData) payload = body
  else if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
    payload = JSON.stringify(body)
  }
  const r = await fetch(BASE + path, { method, headers, body: payload })
  if (!r.ok) {
    let code = 'error', message = r.statusText
    try {
      const j = await r.json()
      code = j?.error?.code ?? code
      message = j?.error?.message ?? message
    } catch { /* not json */ }
    throw new ApiError(r.status, code, message)
  }
  return (raw ? r.text() : r.json()) as Promise<T>
}

export const mediaUrl = (path: string) => {
  const t = token()
  return BASE + path + (t ? `${path.includes('?') ? '&' : '?'}token=${encodeURIComponent(t)}` : '')
}

export type Counters = Record<string, number>
export interface Job {
  id: string; set_id: string; set_title?: string; mode: string; status: string; phase: string; pass_index: number
  providers: string[]; counters: Counters; windows: Record<string, number>; external_budget: number
  external_used: number; error: string | null; retry_at: string | null; requested_action: string | null
  created_at: string; updated_at: string; finished_at: string | null
  passes?: string[]; pass_planned?: number | null; last_error?: string | null; pending_by_provider?: Record<string, number>
}
export type ScanWin = [number, number, 'pending' | 'match' | 'no_match' | 'error' | 'skipped']
export interface DJSet {
  id: string; title: string; dj: string | null; duration_ms: number | null; created_at: string; codec: string | null
  peaks_ready: boolean; latest_job: Job | null; identified?: number
  source: { kind: string; url: string | null; platform: string | null } | null
}
export interface Row {
  kind: 'track' | 'unknown'; start_ms: number; end_ms: number; status: string; artist: string; title: string
  version: string | null; label: string | null; year: number | null; bpm: number | null; key: string | null
  isrc: string | null; first_evidence_ms: number | null; last_evidence_ms: number | null; evidence: number
  providers: string; explanation: string; occurrence_id: string | null; unknown_id: string | null
  recording_id: string | null; version_note: string | null
}
export interface Unknown {
  id: string; set_id: string; set_title: string | null; dj: string | null; start_ms: number; end_ms: number
  status: string; attempts: number; transforms_tried: string[]; best_fragment_ms: number | null; priority: number
  watchlist: boolean; favorite: boolean; notes: string | null; last_attempt_at: string | null
  cluster_id: string | null; cluster_size: number
}
export interface Track {
  id: string; artist: string; title: string; version: string | null; label: string | null; year: number | null
  bpm: number | null; key: string | null; plays: number; djs: number; favorite: boolean; owned: boolean
  prepool: boolean; library_status: string | null; status: string | null; first_seen: string; last_seen: string
}
export interface ProviderStatus {
  name: string; label: string; state: string; external: boolean; enabled: boolean; accepted_terms?: boolean; detail: string
}
export interface Status {
  version: string; ffmpeg: string; data_dir: string; library_tracks: number; index_entries: number
  enabled_providers: string[]; providers: ProviderStatus[]
}
export interface Evidence {
  occurrence: { id: string; status: string; explanation: string; first_evidence_ms: number; last_evidence_ms: number
    est_start_ms: number; est_end_ms: number; is_manual: boolean; version_verified: boolean
    alternatives: { recording_id: string; artist: string | null; title: string | null; status: string }[] }
  recording: { id: string; artist: string; title: string; version: string | null; label: string | null; year: number | null
    isrc: string | null; links: Record<string, string>; provenance: Record<string, string> }
  evidence: { id: string; provider: string; window_start_ms: number; window_duration_ms: number; transform: string
    track_offset_ms: number | null; score: number | null; strength: string }[]
}

export const api = {
  status: () => req<Status>('GET', '/api/v1/status'),
  sets: (q?: string) => req<DJSet[]>('GET', `/api/v1/sets${q ? `?q=${encodeURIComponent(q)}` : ''}`),
  set: (id: string) => req<DJSet>('GET', `/api/v1/sets/${id}`),
  scanMap: (id: string) => req<{ job_id: string | null; status?: string; windows: ScanWin[] }>('GET', `/api/v1/sets/${id}/scan-map`),
  tracklist: (id: string) => req<Row[]>('GET', `/api/v1/sets/${id}/tracklist`),
  peaks: (id: string, n = 3000) => req<{ per_sec: number; peaks: number[] }>('GET', `/api/v1/sets/${id}/peaks?max_points=${n}`),
  upload: (file: File, mode: string | null, title?: string, dj?: string) => {
    const fd = new FormData()
    fd.append('file', file)
    const q = new URLSearchParams()
    if (mode) q.set('scan_mode', mode)
    if (title) q.set('title', title)
    if (dj) q.set('dj', dj)
    return req<{ set_id: string; job_id: string | null }>('POST', `/api/v1/sets/upload?${q}`, fd)
  },
  importUrl: (url: string) => req<{ source_id: string; platform: string; canonical_url: string; needs_file: boolean; message?: string }>('POST', '/api/v1/sets/import-url', { url }),
  scan: (id: string, mode: string) => req<{ job_id: string }>('POST', `/api/v1/sets/${id}/scan`, { mode }),
  jobs: () => req<Job[]>('GET', '/api/v1/jobs'),
  job: (id: string) => req<Job>('GET', `/api/v1/jobs/${id}`),
  jobAction: (id: string, action: 'pause' | 'resume' | 'cancel') => req<Job>('POST', `/api/v1/jobs/${id}/${action}`),
  evidence: (occ: string) => req<Evidence>('GET', `/api/v1/occurrences/${occ}/evidence`),
  correct: (occ: string, body: { action: string; artist?: string; title?: string; version?: string | null; version_verified?: boolean }) =>
    req<{ ok: boolean }>('POST', `/api/v1/occurrences/${occ}/correct`, body),
  addManual: (setId: string, body: { start_ms: number; end_ms: number; artist: string; title: string; version?: string | null }) =>
    req<{ occurrence_id: string }>('POST', `/api/v1/sets/${setId}/occurrences`, body),
  unknowns: (setId?: string) => req<Unknown[]>('GET', `/api/v1/unknowns${setId ? `?set_id=${setId}` : ''}`),
  patchUnknown: (id: string, body: Partial<Pick<Unknown, 'notes' | 'watchlist' | 'favorite' | 'status'>>) => req<Unknown>('PATCH', `/api/v1/unknowns/${id}`, body),
  watchlist: () => req<{ enabled: boolean; interval_hours: number; max_jobs_per_run: number; mode: string }>('GET', '/api/v1/watchlist'),
  setWatchlist: (body: Partial<{ enabled: boolean; interval_hours: number; mode: string }>) => req<unknown>('PUT', '/api/v1/watchlist', body),
  runWatchlist: () => req<{ job_ids: string[] }>('POST', '/api/v1/watchlist/run'),
  clusterUnknowns: () => req<{ regions: number; failed: number; links: number; clusters: number; clustered_regions: number }>('POST', '/api/v1/unknowns/cluster'),
  rescanUnknown: (id: string) => req<{ job_id: string }>('POST', `/api/v1/unknowns/${id}/rescan`),
  tracks: (q?: string) => req<Track[]>('GET', `/api/v1/tracks${q ? `?q=${encodeURIComponent(q)}` : ''}`),
  library: (q?: string) => req<{ total: number; items: { id: string; artist: string | null; title: string | null; version: string | null; label: string | null; year: number | null; bpm: number | null; key: string | null; duration_ms: number | null; path: string }[] }>('GET', `/api/v1/library${q ? `?q=${encodeURIComponent(q)}` : ''}`),
  indexLibrary: (paths: string[]) => req<{ added: number; skipped: number; failed: number; errors: string[] }>('POST', '/api/v1/library/index', { paths }),
  testShazam: () => req<{ ok: boolean; steps: { step: string; ok: boolean; ms: number; detail: string }[] }>('POST', '/api/v1/settings/providers/shazam/test'),
  setProvider: (body: { name: string; enabled?: boolean; accepted_terms?: boolean; min_interval_s?: number }) => req<unknown>('PUT', '/api/v1/settings/providers', body),
  backup: () => req<{ path: string; size: number }>('POST', '/api/v1/maintenance/backup'),
  diagnostics: () => req<Record<string, string | number>>('GET', '/api/v1/maintenance/diagnostics'),
  exportUrl: (id: string, fmt: string) => mediaUrl(`/api/v1/sets/${id}/export?format=${fmt}`),
}

export interface Playlist { id: string; name: string; description: string | null; kind: 'manual' | 'smart'; rules: Rule; items: number | null; created_at: string; updated_at: string }
export type Rule = { op?: 'and' | 'or'; rules?: Rule[]; not?: Rule; field?: string; cmp?: string; value?: unknown }
export interface PlItem { id: string | null; position: number; kind: 'track' | 'unknown'; recording_id?: string; artist: string; title: string; version?: string | null
  label?: string | null; bpm?: number | null; year?: number | null; status?: string | null; owned?: boolean; plays?: number; library_status?: string; timestamp_ms?: number | null; set_id?: string | null }

export const plApi = {
  list: () => req<Playlist[]>('GET', '/api/v1/playlists'),
  create: (body: { name: string; kind?: 'manual' | 'smart'; rules?: Rule; description?: string }) => req<Playlist>('POST', '/api/v1/playlists', body),
  patch: (id: string, body: { name?: string; rules?: Rule }) => req<Playlist>('PATCH', `/api/v1/playlists/${id}`, body),
  remove: (id: string) => req<{ ok: boolean }>('DELETE', `/api/v1/playlists/${id}`),
  items: (id: string, offset = 0, limit = 500) => req<{ total: number; items: PlItem[] }>('GET', `/api/v1/playlists/${id}/items?offset=${offset}&limit=${limit}`),
  add: (id: string, body: { recording_ids?: string[]; set_id?: string; statuses?: string[]; dedupe?: boolean }) => req<{ added: number; duplicates_skipped: number }>('POST', `/api/v1/playlists/${id}/items`, body),
  move: (id: string, item_id: string, after_item_id: string | null) => req<{ ok: boolean }>('POST', `/api/v1/playlists/${id}/move`, { item_id, after_item_id }),
  removeItem: (id: string, item: string) => req<{ ok: boolean }>('DELETE', `/api/v1/playlists/${id}/items/${item}`),
  dedupe: (id: string) => req<{ removed: number }>('POST', `/api/v1/playlists/${id}/dedupe`),
  freeze: (id: string) => req<Playlist>('POST', `/api/v1/playlists/${id}/freeze`),
  preview: (id: string) => req<Record<string, number>>('GET', `/api/v1/playlists/${id}/preview`),
  smartPreview: (rules: Rule) => req<{ total: number; items: PlItem[] }>('POST', '/api/v1/smart/preview?limit=100', { rules }),
  exportUrl: (id: string, fmt: string) => mediaUrl(`/api/v1/playlists/${id}/export?format=${fmt}`),
  patchTrack: (id: string, body: { favorite?: boolean; prepool?: boolean; reviewed?: boolean }) => req<unknown>('PATCH', `/api/v1/tracks/${id}`, body),
  enrich: (id: string) => req<{ matched: boolean; updated?: string[]; message?: string }>('POST', `/api/v1/tracks/${id}/enrich`),
  links: (id: string) => req<Record<string, { url: string; type: 'search' | 'verified' }>>('GET', `/api/v1/tracks/${id}/links`),
  importList: (file: File, fingerprint: boolean) => { const fd = new FormData(); fd.append('file', file); return req<{ added: number; skipped: number; fingerprinted: number; total: number }>('POST', `/api/v1/library/import-list?fingerprint=${fingerprint}`, fd) },
}

export interface PJob { id: string; playlist_id: string; provider: string; status: string; counters: Record<string, number>; external_url: string | null; error: string | null; retry_at: string | null
  items?: { id: string; position: number; status: string; video_id: string | null; note: string | null; artist: string | null; title: string | null; version: string | null; candidates: { video_id: string; title: string; score: number }[] }[] }
export const accApi = {
  accounts: () => req<{ secret_store: string; youtube: { configured: boolean; connected: boolean; state: string; note: string; quota: Record<string, number | string> }; [k: string]: unknown }>('GET', '/api/v1/accounts'),
  setClient: (client_id: string, client_secret?: string) => req<unknown>('PUT', '/api/v1/accounts/youtube/client', { client_id, client_secret: client_secret || null }),
  connect: () => req<{ auth_url: string; opened_browser: boolean }>('POST', '/api/v1/accounts/youtube/connect'),
  disconnect: () => req<unknown>('POST', '/api/v1/accounts/youtube/disconnect'),
  estimate: (pid: string) => req<{ tracks: number; already_mapped: number; searches: number; units: number; estimated_days: number; quota: Record<string, number | string> }>('GET', `/api/v1/playlists/${pid}/push/estimate`),
  push: (pid: string, body: { privacy: string; accept_likely: boolean; target_playlist_id?: string | null }) => req<{ job_id: string }>('POST', `/api/v1/playlists/${pid}/push`, body),
  jobs: () => req<PJob[]>('GET', '/api/v1/playlist-jobs'),
  job: (id: string) => req<PJob>('GET', `/api/v1/playlist-jobs/${id}`),
  action: (id: string, a: string) => req<PJob>('POST', `/api/v1/playlist-jobs/${id}/${a}`),
  choose: (id: string, item: string, video_id: string | null) => req<unknown>('POST', `/api/v1/playlist-jobs/${id}/items/${item}/choose`, { video_id }),
}

export const fmtTime = (ms: number | null | undefined) => {
  if (ms == null) return '—'
  const s = Math.max(0, Math.floor(ms / 1000))
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60
  return h ? `${h}:${String(m).padStart(2, '0')}:${String(sec).padStart(2, '0')}` : `${String(m).padStart(2, '0')}:${String(sec).padStart(2, '0')}`
}
