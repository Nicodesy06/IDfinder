"""Secrets live in the OS keychain (Keychain / Credential Manager / Secret Service) via keyring.
If no backend is available, secrets are kept in memory for this session only (user must log in again)."""

from __future__ import annotations

import logging
import threading

log = logging.getLogger(__name__)
SERVICE = "DJIDHunter"
_mem: dict[str, str] = {}
_lock = threading.Lock()
_force_memory = False


def use_memory_only(flag: bool = True) -> None:
    global _force_memory
    _force_memory = flag


def _kr():
    if _force_memory:
        return None
    try:
        import keyring
        from keyring.backends.fail import Keyring as FailKeyring

        k = keyring.get_keyring()
        if isinstance(k, FailKeyring) or "fail" in type(k).__module__:
            return None
        return keyring
    except Exception:  # noqa: BLE001
        return None


def backend_name() -> str:
    k = _kr()
    return type(k.get_keyring()).__name__ if k else "session-memory (no OS keychain available)"


def set_secret(name: str, value: str) -> None:
    k = _kr()
    if k:
        try:
            k.set_password(SERVICE, name, value)
            return
        except Exception as e:  # noqa: BLE001
            log.warning("keyring unavailable (%s); keeping secret in memory for this session", e.__class__.__name__)
    with _lock:
        _mem[name] = value


def get_secret(name: str) -> str | None:
    k = _kr()
    if k:
        try:
            v = k.get_password(SERVICE, name)
            if v is not None:
                return v
        except Exception:  # noqa: BLE001
            pass
    with _lock:
        return _mem.get(name)


def delete_secret(name: str) -> None:
    k = _kr()
    if k:
        try:
            k.delete_password(SERVICE, name)
        except Exception:  # noqa: BLE001
            pass
    with _lock:
        _mem.pop(name, None)
