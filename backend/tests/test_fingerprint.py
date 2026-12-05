import numpy as np

from app.recognition.fingerprint import SR, LandmarkIndex, fingerprint_pcm, fingerprint_stream
from tests.synth import synth_track


def _lib(tmp_path, n=20):
    idx = LandmarkIndex(tmp_path / "idx")
    tracks = {}
    for i in range(n):
        x = synth_track(i, 60, SR)
        tracks[i] = x
        h, f = fingerprint_pcm(x)
        idx.add(i, h, f)
    idx.flush()
    return idx, tracks


def test_match_offset_and_noise(tmp_path):
    idx, tracks = _lib(tmp_path)
    rng = np.random.default_rng(0)
    for i in (2, 9, 17):
        start = 20 * SR + 123
        q = tracks[i][start:start + 10 * SR] * 0.5 + rng.normal(0, 0.03, 10 * SR).astype(np.float32)
        h, f = fingerprint_pcm(q)
        m = idx.query(h, f)
        assert m[0].track_idx == i
        assert abs(m[0].offset_ms - 20_011) < 100
        assert m[0].aligned >= 2.5 * max(1, m[1].aligned)


def test_negative_query_stays_low(tmp_path):
    idx, _ = _lib(tmp_path)
    q = synth_track(12345, 12, SR)
    h, f = fingerprint_pcm(q)
    m = idx.query(h, f)
    assert not m or m[0].aligned < 10


def test_stream_equals_whole(tmp_path):
    x = synth_track(3, 60, SR)
    h1, f1 = fingerprint_pcm(x)
    h2, f2 = fingerprint_stream([x[i:i + 7 * SR] for i in range(0, len(x), 7 * SR)])
    a = set(zip(h1.tolist(), f1.tolist(), strict=True))
    b = set(zip(h2.tolist(), f2.tolist(), strict=True))
    assert len(a & b) / len(a) > 0.85


def test_index_persistence_and_remove(tmp_path):
    idx, tracks = _lib(tmp_path, 5)
    g = idx.generation
    idx2 = LandmarkIndex(tmp_path / "idx")
    assert idx2.size() == idx.size()
    idx2.remove(3)
    assert idx2.generation == g + 1
    h, f = fingerprint_pcm(tracks[3][10 * SR:20 * SR])
    m = idx2.query(h, f)
    assert not m or m[0].track_idx != 3
