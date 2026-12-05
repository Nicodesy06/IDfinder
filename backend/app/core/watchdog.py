"""Exit when the desktop shell that launched us dies (no orphaned backend after crash/kill)."""

from __future__ import annotations

import os
import sys
import threading
import time


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes

        k32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k32.GetExitCodeProcess(h, ctypes.byref(code))
        k32.CloseHandle(h)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:  # Linux: a zombie (exited, not yet reaped) counts as dead
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return True


def start_parent_watchdog(interval_s: float = 2.0) -> threading.Thread | None:
    raw = os.environ.get("DJIH_PARENT_PID")
    if not raw or not raw.isdigit():
        return None
    pid = int(raw)

    def loop() -> None:
        while True:
            time.sleep(interval_s)
            if not pid_alive(pid) or (sys.platform != "win32" and os.getppid() != pid):
                os._exit(0)  # worker checkpoints are transactional; leases expire and jobs resume next start

    t = threading.Thread(target=loop, name="djih-parent-watchdog", daemon=True)
    t.start()
    return t
