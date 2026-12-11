"""SSH tunnel (port forwarding) process management with a small JSON state file."""
from __future__ import annotations

import json
import os
import signal
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional


def default_state_path() -> Path:
    return Path.home() / ".local" / "state" / "vps-toolkit" / "tunnels.json"


def load_state(state_path) -> List[Dict]:
    p = Path(state_path)
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return data if isinstance(data, list) else []


def save_state(state_path, records: List[Dict]) -> None:
    p = Path(state_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")


def pid_exists(pid: int) -> bool:
    if not pid:
        return False
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def build_ssh_forward_command(config_path, alias, local_port, remote_host="127.0.0.1", remote_port=None, dynamic=False) -> List[str]:
    cmd = ["ssh", "-N", "-F", str(config_path), "-o", "BatchMode=yes", "-o", "ExitOnForwardFailure=yes"]
    if dynamic:
        cmd += ["-D", "%d" % int(local_port)]
    else:
        cmd += ["-L", "%d:%s:%d" % (int(local_port), remote_host, int(remote_port))]
    cmd.append(alias)
    return cmd


def start_tunnel(state_path, config_path, name, alias, local_port, remote_host="127.0.0.1", remote_port=None, dynamic=False, popen=None) -> Dict:
    records = load_state(state_path)
    if any(r.get("name") == name for r in records):
        raise ValueError("tunnel %r already exists" % name)
    if not dynamic and remote_port is None:
        raise ValueError("remote_port is required unless dynamic=True")
    cmd = build_ssh_forward_command(config_path, alias, local_port, remote_host, remote_port, dynamic=dynamic)
    popen_fn = popen or subprocess.Popen
    kwargs = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name != "nt":
        kwargs["start_new_session"] = True
    proc = popen_fn(cmd, **kwargs)
    time.sleep(0.2)
    poll = proc.poll() if hasattr(proc, "poll") else None
    if poll is not None:
        raise RuntimeError("ssh exited immediately with code %s" % poll)
    record = {
        "name": name,
        "alias": alias,
        "local_port": int(local_port),
        "remote_host": remote_host if not dynamic else None,
        "remote_port": int(remote_port) if remote_port is not None else None,
        "dynamic": bool(dynamic),
        "pid": int(getattr(proc, "pid", 0) or 0),
        "started_at": datetime.now(timezone.utc).isoformat(),
    }
    records.append(record)
    save_state(state_path, records)
    return record


def stop_tunnel(state_path, name, kill_fn=None, pid_exists_fn=None) -> Dict:
    records = load_state(state_path)
    record = None
    remaining = []
    for r in records:
        if r.get("name") == name and record is None:
            record = r
        else:
            remaining.append(r)
    if record is None:
        raise KeyError(name)
    check = pid_exists_fn or pid_exists
    kill = kill_fn or os.kill
    pid = int(record.get("pid") or 0)
    if pid and check(pid):
        try:
            kill(pid, signal.SIGTERM)
        except OSError:
            pass
    save_state(state_path, remaining)
    return record



def stop_all_tunnels(state_path, kill_fn=None, pid_exists_fn=None) -> List[Dict]:
    stopped = []
    for record in list(load_state(state_path)):
        stopped.append(stop_tunnel(state_path, record.get("name"), kill_fn=kill_fn, pid_exists_fn=pid_exists_fn))
    return stopped


def prune_dead_tunnels(state_path, pid_exists_fn=None) -> List[Dict]:
    check = pid_exists_fn or pid_exists
    alive: List[Dict] = []
    removed: List[Dict] = []
    for record in load_state(state_path):
        if check(int(record.get("pid") or 0)):
            alive.append(record)
        else:
            removed.append(record)
    save_state(state_path, alive)
    return removed
