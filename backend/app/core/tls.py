"""Make sure outbound HTTPS (ShazamIO via aiohttp, MusicBrainz, YouTube) has CA certificates.

python.org builds of Python on macOS (used for the macOS installer) do not read the system keychain;
they look for an OpenSSL cert file that does not exist inside the bundled app, so every TLS handshake
fails. If no usable CA file is configured we point OpenSSL at certifi's bundle (shipped with the app).
TLS verification is never disabled.
"""

from __future__ import annotations

import os
import ssl


def ca_count() -> int:
    return int(ssl.create_default_context().cert_store_stats().get("x509_ca", 0))


def ensure_ca_bundle() -> str:
    """Returns where CA certificates come from: 'system', 'env' or 'certifi'."""
    if os.environ.get("SSL_CERT_FILE") or os.environ.get("SSL_CERT_DIR"):
        return "env"
    if ca_count() > 0:
        return "system"
    try:
        import certifi
    except ImportError:  # pragma: no cover - certifi is a dependency (via httpx)
        return "system"
    os.environ["SSL_CERT_FILE"] = certifi.where()
    return "certifi"
