# Security
- Backend binds to 127.0.0.1 by default; non-loopback refuses to start without `DJIH_AUTH_TOKEN`.
- Desktop: random per-session token, loopback-only, no Tauri IPC permissions for the backend-served UI.
- URL import: https/http only, platform allowlist (SoundCloud/YouTube/Mixcloud), no credentials/ports; no server-side fetch yet.
- Uploads: extension allowlist, size limit, FFprobe validation before storage; subprocesses never use a shell.
- CSV exports neutralise formula injection. Structured errors; no secrets in logs or DB.
Report vulnerabilities privately via GitHub Security Advisories on this repository.
