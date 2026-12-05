# Known limitations (0.1.0)
- **No global catalog**: recognition is limited to your indexed library unless you opt into the experimental ShazamIO adapter. The global-recognition requirement is therefore **not met** by an authorised free provider.
- Recognition quality numbers come from synthetic fixtures (`backend/tests/synth.py`), not real DJ sets. No real-set benchmark with ground truth has been run yet.
- Key-locked tempo changes (time-stretch without pitch change) are not specifically handled; resample-style pitch changes are.
- YouTube/SoundCloud links are stored as metadata only; audio must be supplied as a file.
- Playlists: only Soundiiz TXT export; YouTube OAuth, Universal Playlist and Smart Collections are not implemented yet.
- Metadata enrichment (MusicBrainz), Rekordbox/M3U/CSV import: not implemented yet.
- macOS/Windows installers have not been built or launched yet (Linux deb/AppImage built and smoke-tested).
- FFmpeg bundling in release CI uses BtbN LGPL builds (Windows/Linux); not executed/verified locally. macOS relies on a system FFmpeg.
- Unsigned builds: Windows SmartScreen / macOS Gatekeeper warnings are expected (no paid certificates).
