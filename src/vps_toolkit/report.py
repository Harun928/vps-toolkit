"""Fleet report building and rendering for the export command."""
from __future__ import annotations

import dataclasses
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, Optional

from .health import check_host
from .sshconfig import (
    classify_key_file,
    concrete_aliases,
    diagnose,
    entry_for_alias,
    load_ssh_config,
)


def build_report(config_path, include_check=False, timeout=60, check_fn=None) -> Dict:
    """Build a JSON-serializable fleet report from an ssh config."""
    config_path = Path(config_path)
    parsed = load_ssh_config(config_path)
    raw_text = None
    if config_path.exists():
        raw_text = config_path.read_text(encoding="utf-8-sig", errors="replace")
    findings = diagnose(parsed, raw_text=raw_text, config_dir=str(config_path.parent))
    fn: Callable = check_fn or check_host
    hosts = []
    for alias in concrete_aliases(parsed):
        entry = entry_for_alias(parsed, alias)
        key = entry.get("IdentityFile") if entry else None
        item = {
            "alias": alias,
            "hostname": entry.get("HostName") if entry else None,
            "user": entry.get("User") if entry else None,
            "port": entry.get("Port") if entry else None,
            "identity_file": key,
            "key_status": classify_key_file(key) if key else "none",
            "source_file": entry.source_file if entry else None,
            "tags": list(entry.tags) if entry and getattr(entry, "tags", None) else [],
            "doctor_findings": [
                {"severity": f.severity, "message": f.message}
                for f in findings if f.alias == alias
            ],
        }
        if include_check:
            r = fn(alias, timeout=timeout, config_path=config_path)
            health = dataclasses.asdict(r)
            health["warnings"] = r.warnings
            health["ok"] = r.ok
            health["mem_avail_pct"] = r.mem_avail_pct
            item["health"] = health
        hosts.append(item)
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "config": str(config_path),
        "include_check": bool(include_check),
        "hosts": hosts,
        "doctor_findings": [
            {"severity": f.severity, "alias": f.alias, "message": f.message}
            for f in findings
        ],
    }


def render_markdown(report: Dict) -> str:
    lines = []
    lines.append("# vps-toolkit fleet report")
    lines.append("")
    lines.append("Generated: %s" % report.get("generated_at", "?"))
    lines.append("Config: `%s`" % report.get("config", "?"))
    lines.append("")
    lines.append("## Hosts (%d)" % len(report.get("hosts", [])))
    for h in report.get("hosts", []):
        lines.append("")
        lines.append("### %s" % h["alias"])
        lines.append("- Host: %s@%s port %s" % (h.get("user") or "-", h.get("hostname") or "-", h.get("port") or "-"))
        lines.append("- Key: %s (%s)" % (h.get("identity_file") or "-", h.get("key_status") or "-"))
        if h.get("source_file"):
            lines.append("- Source: `%s`" % h["source_file"])
        if h.get("tags"):
            lines.append("- Tags: %s" % ", ".join(h["tags"]))
        health = h.get("health")
        if health:
            if health.get("error"):
                lines.append("- Health: ERROR %s" % health["error"])
            else:
                lines.append("- Health: ok=%s os=%s load=%.2f mem_avail=%d%% disk=%d%% failed=%d pending=%d" % (
                    health.get("ok"), health.get("os") or "?", health.get("load1") or 0,
                    health.get("mem_avail_pct", -1), health.get("disk_pct", -1),
                    health.get("failed_services", -1), health.get("pending_updates", -1),
                ))
                for w in health.get("warnings", []):
                    lines.append("- Warning: %s" % w)
        for f in h.get("doctor_findings", []):
            lines.append("- Doctor [%s]: %s" % (f["severity"], f["message"]))
    return "\n".join(lines) + "\n"
