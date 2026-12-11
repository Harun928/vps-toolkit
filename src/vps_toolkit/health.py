"""Agentless fleet health checks over SSH.

One short bash script is fed to ``bash -s`` on the remote host; it prints
``KEY=VALUE`` lines which are parsed locally. Nothing is installed on the
remote machine, and one unreachable host becomes a failed report instead of
aborting the whole run.
"""
from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional

REMOTE_SCRIPT = r"""echo "HOSTNAME=$(hostname 2>/dev/null)"
echo "OS=$(lsb_release -ds 2>/dev/null || grep '^PRETTY_NAME=' /etc/os-release 2>/dev/null | cut -d= -f2- | tr -d '"')"
echo "UPTIME_SEC=$(awk '{print int($1)}' /proc/uptime 2>/dev/null)"
echo "LOAD1=$(awk '{print $1}' /proc/loadavg 2>/dev/null)"
echo "MEM_TOTAL_KB=$(awk '/^MemTotal:/ {print $2}' /proc/meminfo 2>/dev/null)"
echo "MEM_AVAIL_KB=$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo 2>/dev/null)"
echo "DISK_PCT=$(df --output=pcent / 2>/dev/null | tail -1 | tr -dc '0-9')"
echo "FAILED_SERVICES=$(systemctl --failed --no-legend 2>/dev/null | wc -l)"
if command -v apt-get >/dev/null 2>&1; then
  echo "PENDING_UPDATES=$(apt list --upgradable 2>/dev/null | tail -n +2 | wc -l)"
else
  echo "PENDING_UPDATES=-1"
fi
echo "SSH_FAILS_24H=$(journalctl -u ssh --since '24 hours ago' --no-pager 2>/dev/null | grep -c 'Failed password')"
echo "REBOOT_REQUIRED=$([ -e /var/run/reboot-required ] && echo 1 || echo 0)"
"""


@dataclass
class HealthReport:
    alias: str
    hostname: str = ""
    os: str = ""
    uptime_sec: int = -1
    load1: float = -1.0
    mem_total_kb: int = -1
    mem_avail_kb: int = -1
    disk_pct: int = -1
    failed_services: int = -1
    pending_updates: int = -1
    ssh_fails_24h: int = -1
    reboot_required: bool = False
    error: str = ""
    elapsed_sec: float = 0.0

    @property
    def mem_avail_pct(self) -> int:
        if self.mem_total_kb > 0 and self.mem_avail_kb >= 0:
            return int(self.mem_avail_kb * 100 / self.mem_total_kb)
        return -1

    @property
    def warnings(self) -> List[str]:
        out: List[str] = []
        if self.error:
            return out
        if 0 <= self.mem_avail_pct < 10:
            out.append("memory available below 10%% (%d%%)" % self.mem_avail_pct)
        if self.disk_pct > 85:
            out.append("root disk above 85%% (%d%%)" % self.disk_pct)
        if self.failed_services > 0:
            out.append("%d failed systemd service(s)" % self.failed_services)
        if self.ssh_fails_24h > 50:
            out.append("%d failed SSH password attempts in 24h" % self.ssh_fails_24h)
        if self.reboot_required:
            out.append("reboot required (kernel/packages updated)")
        if self.elapsed_sec > 20:
            out.append("slow response (%.1fs)" % self.elapsed_sec)
        return out

    @property
    def ok(self) -> bool:
        return not self.error and not self.warnings


def parse_health_output(text: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for line in text.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            out[key.strip()] = value.strip()
    return out


def _to_int(value: Optional[str], default: int = -1) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _to_float(value: Optional[str], default: float = -1.0) -> float:
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return default


def report_from_output(alias: str, text: str) -> HealthReport:
    raw = parse_health_output(text)
    return HealthReport(
        alias=alias,
        hostname=raw.get("HOSTNAME", ""),
        os=raw.get("OS", ""),
        uptime_sec=_to_int(raw.get("UPTIME_SEC")),
        load1=_to_float(raw.get("LOAD1")),
        mem_total_kb=_to_int(raw.get("MEM_TOTAL_KB")),
        mem_avail_kb=_to_int(raw.get("MEM_AVAIL_KB")),
        disk_pct=_to_int(raw.get("DISK_PCT")),
        failed_services=_to_int(raw.get("FAILED_SERVICES")),
        pending_updates=_to_int(raw.get("PENDING_UPDATES")),
        ssh_fails_24h=_to_int(raw.get("SSH_FAILS_24H")),
        reboot_required=raw.get("REBOOT_REQUIRED") == "1",
    )


def check_host(alias: str, timeout: int = 60, ssh_bin: str = "ssh", config_path=None) -> HealthReport:
    cmd = [
        ssh_bin,
        "-o", "BatchMode=yes",
        "-o", "ConnectTimeout=15",
    ]
    if config_path is not None:
        cmd += ["-F", str(config_path)]
    cmd += [
        alias,
        "bash", "-s",
    ]
    started = time.monotonic()
    try:
        proc = subprocess.run(
            cmd, input=REMOTE_SCRIPT, capture_output=True, text=True, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return HealthReport(alias=alias, error="timeout after %ds" % timeout, elapsed_sec=time.monotonic() - started)
    except OSError as exc:
        return HealthReport(alias=alias, error="cannot run ssh: %s" % exc, elapsed_sec=time.monotonic() - started)
    if proc.returncode != 0:
        first = (proc.stderr or proc.stdout or "").strip().splitlines()
        return HealthReport(alias=alias, error=first[0] if first else "ssh exit %d" % proc.returncode, elapsed_sec=time.monotonic() - started)
    report = report_from_output(alias, proc.stdout)
    report.elapsed_sec = time.monotonic() - started
    if not report.hostname and not report.os:
        report.error = "no health data received"
    return report


def format_report(report: HealthReport) -> str:
    if report.error:
        return "FAIL %s  %s" % (report.alias, report.error)
    status = "OK  " if report.ok else "WARN"
    lines = [
        "%s %s  os=%s load=%.2f mem_avail=%d%% disk=%d%% failed=%d pending=%d ssh_fails24h=%d time=%.1fs"
        % (
            status, report.alias, report.os or "?", report.load1 if report.load1 >= 0 else 0,
            report.mem_avail_pct, report.disk_pct, report.failed_services,
            report.pending_updates, report.ssh_fails_24h, report.elapsed_sec,
        )
    ]
    for warning in report.warnings:
        lines.append("     - %s" % warning)
    return "\n".join(lines)
