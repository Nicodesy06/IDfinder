# Provider limitations
| Provider | Status | Network | Notes |
|---|---|---|---|
| Local fingerprint | **Ready** (default) | none | Only recognises tracks in *your* indexed library. Landmark hashes; robust to EQ/noise/lossy; pitch/tempo via Hunter recovery (resampling inverse, ±2–8 %). Thresholds calibrated on synthetic fixtures only. |
| ShazamIO 0.9 | **Experimental, OFF** | sends 12 s audio excerpts (WAV) to an unofficial Shazam endpoint | MIT client, but no authorisation to use the service is guaranteed. Enable only if applicable terms allow your use (Settings → opt-in confirmation). Bundled in all installers since 0.1.0 but **disabled** until the user enables it and accepts the terms in Settings. Rate-limited pacing (≥3 s, default 6 s, adjustable in Settings), 25 s hard timeout per request, stops on 429. Probed every 60 s (Hunter 45 s) in the coarse pass and skipped where the local library already identified the audio. Never counted as independent of another Shazam wrapper. |
| AcoustID | Not implemented | — | Free non-commercial, needs app key; ineffective on mix fragments (planned as complement only). |
| MusicBrainz | Not implemented | — | Planned for metadata (1 req/s, identifying User-Agent, cache). |
| YouTube Data API | Implemented, off until the user configures their own OAuth client | User's own Google Cloud OAuth client (Desktop app) | Private playlists by default; search.list counted in a 100/day bucket, playlistItems.insert 50 units, 10,000 units/day, reset midnight Pacific. On quota/auth errors the job checkpoints and pauses (no retries that bypass quota). Uncertain inserts are verified remotely before retry to avoid duplicates. Not yet exercised against live Google in CI. |
| Spotify / SoundCloud API | Not planned as baseline | — | Require Premium (Spotify dev mode) / Artist Pro (SoundCloud). |
| Soundiiz | Export only | none | TXT in blocks of ≤200 tracks; import is manual on soundiiz.com. |

Privacy: with only the local provider enabled, no audio, fingerprint or metadata leaves your machine.
