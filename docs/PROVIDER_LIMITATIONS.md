# Provider limitations
| Provider | Status | Network | Notes |
|---|---|---|---|
| Local fingerprint | **Ready** (default) | none | Only recognises tracks in *your* indexed library. Landmark hashes; robust to EQ/noise/lossy; pitch/tempo via Hunter recovery (resampling inverse, ±2–8 %). Thresholds calibrated on synthetic fixtures only. |
| ShazamIO 0.9 | **Experimental, OFF** | sends 12 s audio excerpts (WAV) to an unofficial Shazam endpoint | MIT client, but no authorisation to use the service is guaranteed. Enable only if applicable terms allow your use (Settings → opt-in confirmation). Not installed by default (`uv add shazamio` to test). Rate-limited pacing (≥3 s, default 6 s), stops on 429. Never counted as independent of another Shazam wrapper. |
| AcoustID | Not implemented | — | Free non-commercial, needs app key; ineffective on mix fragments (planned as complement only). |
| MusicBrainz | Not implemented | — | Planned for metadata (1 req/s, identifying User-Agent, cache). |
| YouTube Data API | Not implemented | — | Planned: OAuth desktop, private playlists, quota tracker (search.list 100/day bucket; insert 50 units). |
| Spotify / SoundCloud API | Not planned as baseline | — | Require Premium (Spotify dev mode) / Artist Pro (SoundCloud). |
| Soundiiz | Export only | none | TXT in blocks of ≤200 tracks; import is manual on soundiiz.com. |

Privacy: with only the local provider enabled, no audio, fingerprint or metadata leaves your machine.
