"""CA certificates fallback (macOS installer ships python.org Python without a CA file)."""

import os

import certifi

from app.core import tls


def test_falls_back_to_certifi_when_no_system_ca(monkeypatch):
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    monkeypatch.delenv("SSL_CERT_DIR", raising=False)
    monkeypatch.setattr(tls, "ca_count", lambda: 0)
    assert tls.ensure_ca_bundle() == "certifi"
    assert os.environ["SSL_CERT_FILE"] == certifi.where()


def test_keeps_system_or_user_configuration(monkeypatch):
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    monkeypatch.delenv("SSL_CERT_DIR", raising=False)
    monkeypatch.setattr(tls, "ca_count", lambda: 120)
    assert tls.ensure_ca_bundle() == "system" and "SSL_CERT_FILE" not in os.environ
    monkeypatch.setenv("SSL_CERT_FILE", "/custom/ca.pem")
    assert tls.ensure_ca_bundle() == "env" and os.environ["SSL_CERT_FILE"] == "/custom/ca.pem"


def test_certifi_bundle_loads():
    import ssl
    ctx = ssl.create_default_context(cafile=certifi.where())
    assert ctx.cert_store_stats()["x509_ca"] > 50
