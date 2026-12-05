# Test results

## Synthetic recognition benchmark

Library 40 synthetic tracks; 6 synthetic mixes (7 known + 1 absent track each, 10 s crossfades, alternating low-pass EQ, gain changes, MP3 128k). Metric per occurrence (Confirmed+Likely only).
Synthetic audio only — **not** evidence of performance on real DJ sets.

| set | split | condition | mode | TP | FP | FN | precision | recall | F1 | median start err (s) | windows | time (s) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | dev | clean-ish | fast | 7 | 0 | 0 | 1.00 | 1.00 | 1.00 | 0.0 | 12 | 1.1 |
| 0 | dev | clean-ish | deep | 7 | 0 | 0 | 1.00 | 1.00 | 1.00 | 0.0 | 28 | 2.2 |
| 0 | dev | clean-ish | hunter | 7 | 0 | 0 | 1.00 | 1.00 | 1.00 | 0.0 | 45 | 3.1 |
| 1 | holdout | noisy | fast | 7 | 0 | 0 | 1.00 | 1.00 | 1.00 | 0.0 | 12 | 1.7 |
| 1 | holdout | noisy | deep | 7 | 0 | 0 | 1.00 | 1.00 | 1.00 | 0.0 | 28 | 2.3 |
| 1 | holdout | noisy | hunter | 7 | 0 | 0 | 1.00 | 1.00 | 1.00 | 0.0 | 45 | 2.8 |
| 2 | dev | pitched ±2-6% | fast | 2 | 0 | 5 | 1.00 | 0.29 | 0.44 | 0.0 | 12 | 1.0 |
| 2 | dev | pitched ±2-6% | deep | 2 | 0 | 5 | 1.00 | 0.29 | 0.44 | 0.0 | 49 | 4.2 |
| 2 | dev | pitched ±2-6% | hunter | 7 | 0 | 0 | 1.00 | 1.00 | 1.00 | 0.2 | 157 | 13.9 |
| 3 | holdout | clean-ish | fast | 7 | 0 | 0 | 1.00 | 1.00 | 1.00 | 0.0 | 12 | 1.2 |
| 3 | holdout | clean-ish | deep | 7 | 0 | 0 | 1.00 | 1.00 | 1.00 | 0.0 | 29 | 2.7 |
| 3 | holdout | clean-ish | hunter | 7 | 0 | 0 | 1.00 | 1.00 | 1.00 | 0.0 | 46 | 3.1 |
| 4 | dev | noisy | fast | 6 | 0 | 1 | 1.00 | 0.86 | 0.92 | 0.0 | 12 | 1.2 |
| 4 | dev | noisy | deep | 7 | 0 | 0 | 1.00 | 1.00 | 1.00 | 0.0 | 28 | 2.5 |
| 4 | dev | noisy | hunter | 7 | 0 | 0 | 1.00 | 1.00 | 1.00 | 0.0 | 45 | 3.2 |
| 5 | holdout | pitched ±2-6% | fast | 1 | 0 | 6 | 1.00 | 0.14 | 0.25 | 0.0 | 12 | 1.2 |
| 5 | holdout | pitched ±2-6% | deep | 1 | 0 | 6 | 1.00 | 0.14 | 0.25 | 0.0 | 64 | 5.8 |
| 5 | holdout | pitched ±2-6% | hunter | 5 | 0 | 2 | 1.00 | 0.71 | 0.83 | 0.2 | 131 | 11.6 |

### Totals by mode

| mode | TP | FP | FN | precision | recall |
|---|---|---|---|---|---|
| fast | 30 | 0 | 12 | 1.000 | 0.714 |
| deep | 31 | 0 | 11 | 1.000 | 0.738 |
| hunter | 40 | 0 | 2 | 1.000 | 0.952 |

Ablation note: the band-diversity rule (aligned hashes must span ≥3 frequency bands) was added after a dev-set
false positive where a +6 % pitched track's kick pattern aligned with another track ~6 % faster. Before: deep/hunter
1 FP each; after: 0 FP, hunter recall 0.929 → 0.952. Holdout sets were not used for tuning.

## Automated tests (2026-12-05, Linux container)
- `backend`: `uv run pytest -q` → **22 passed** (fingerprint, fusion/planner units, e2e deep/hunter/pause-resume-cache,
  API flow incl. upload → worker scan → corrections persist across rescan → exports → HTTP Range → backup, security, token auth,
  ShazamIO parser + mocked adapter incl. 429, parent-PID watchdog).
- `frontend`: `npm run build` (tsc + vite) passes; Playwright smoke over all pages: 0 console errors (desktop 1440×900 and 390×844).
- Packaging: PyInstaller onedir `--health`, serve, index, scan OK (Unicode path with spaces). Tauri `.deb` installed and launched under Xvfb.

## Not run
- Real DJ sets with ground truth (none available in this environment).
- External providers (ShazamIO not installed/enabled; no authorisation verified).
- Windows/macOS builds; FFmpeg bundle fetch; installer upgrade/uninstall tests.
