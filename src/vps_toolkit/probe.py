"""TCP reachability probes for ssh config hosts (no SSH login needed)."""
from __future__ import annotations

import socket
import time
from dataclasses import dataclass


@dataclass
class ProbeResult:
    alias: str
    hostname: str
    port: int
    ok: bool = False
    latency_ms: float = -1.0
    error: str = ""


def probe_tcp(hostname: str, port: int, timeout: float = 3.0) -> ProbeResult:
    started = time.monotonic()
    try:
        with socket.create_connection((hostname, int(port)), timeout=timeout):
            pass
    except (OSError, ValueError) as exc:
        return ProbeResult(alias="", hostname=hostname, port=int(port), ok=False, error=str(exc))
    return ProbeResult(
        alias="", hostname=hostname, port=int(port), ok=True,
        latency_ms=round((time.monotonic() - started) * 1000.0, 1),
    )


def probe_entry(alias: str, entry, timeout: float = 3.0) -> ProbeResult:
    hostname = (entry.get("HostName") or alias) if entry else alias
    raw_port = entry.get("Port") if entry else None
    try:
        port = int(raw_port) if raw_port else 22
    except ValueError:
        return ProbeResult(alias=alias, hostname=hostname, port=0, ok=False, error="invalid port value: %r" % raw_port)
    result = probe_tcp(hostname, port, timeout=timeout)
    result.alias = alias
    return result
