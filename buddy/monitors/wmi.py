"""Minimal WMI access through pywin32 (no extra dependency)."""

from __future__ import annotations

import threading

_local = threading.local()  # COM objects belong to the thread that made them


def query(namespace: str, wql: str) -> list:
    """Run a WQL query. The calling thread must have initialised COM.

    Raises on any failure (missing namespace, access denied, no pywin32).
    """
    import win32com.client  # imported lazily: only needed for battery/temperature

    services = _local.__dict__.setdefault("services", {})
    service = services.get(namespace)
    if service is None:
        service = win32com.client.GetObject("winmgmts:\\\\.\\" + namespace)
        services[namespace] = service
    try:
        return list(service.ExecQuery(wql))
    except Exception:
        services.pop(namespace, None)  # reconnect next time
        raise
