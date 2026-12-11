"""vps-toolkit CLI: list / add / doctor / check / exec over ~/.ssh/config."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
from datetime import datetime, timezone
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import List, Optional

from . import __version__
from .health import check_host, format_report
from .probe import probe_entry
from .report import build_report, render_markdown
from .tunnels import default_state_path, load_state, pid_exists, prune_dead_tunnels, start_tunnel, stop_all_tunnels, stop_tunnel
from .sshconfig import (
    add_host_to_config,
    classify_key_file,
    concrete_aliases,
    diagnose,
    Finding,
    aliases_with_tags,
    entry_for_alias,
    known_hosts_candidates,
    parse_effective_config,
    load_ssh_config,
    parse_tag_filter,
    parse_ssh_config_file,
)

DEFAULT_CONFIG = Path.home() / ".ssh" / "config"


def _load(config_path: Path):
    if not config_path.exists():
        raise SystemExit("ssh config not found: %s" % config_path)
    return load_ssh_config(config_path)


def _generate_key(key_path: Path, comment: str) -> None:
    key_path.parent.mkdir(parents=True, exist_ok=True)
    print("Generating ed25519 key pair: %s" % key_path)
    proc = subprocess.run([
        "ssh-keygen", "-t", "ed25519", "-f", str(key_path), "-N", "", "-C", comment,
    ])
    if proc.returncode != 0:
        raise SystemExit("ssh-keygen failed with exit code %d" % proc.returncode)
    pub = key_path.with_name(key_path.name + ".pub")
    if pub.exists():
        print("\nPublic key (add it on the server / provider panel):")
        print(pub.read_text(encoding="utf-8", errors="replace").strip())


def cmd_list(args) -> int:
    parsed = _load(Path(args.config))
    rows = []
    selected = aliases_with_tags(parsed, parse_tag_filter(getattr(args, "tags", None)))
    for alias in selected:
        entry = entry_for_alias(parsed, alias)
        key = entry.get("IdentityFile") if entry else None
        rows.append({
            "alias": alias,
            "hostname": entry.get("HostName") if entry else None,
            "user": entry.get("User") if entry else None,
            "port": entry.get("Port") if entry else None,
            "identity_file": key,
            "source_file": entry.source_file if entry else None,
            "tags": list(entry.tags) if entry and getattr(entry, "tags", None) else [],
            "key_status": classify_key_file(key) if key else "none",
        })
    if getattr(args, "probe", False):
        probe_pairs = [(r["alias"], entry_for_alias(parsed, r["alias"])) for r in rows]
        with ThreadPoolExecutor(max_workers=min(16, len(probe_pairs) or 1)) as pool:
            probe_results = list(pool.map(lambda pair: probe_entry(pair[0], pair[1], timeout=getattr(args, "probe_timeout", 3.0)), probe_pairs))
        for r, pr in zip(rows, probe_results):
            r["probe"] = {"ok": pr.ok, "latency_ms": pr.latency_ms, "error": pr.error}
            r["_probe_text"] = ("UP %.1fms" % pr.latency_ms) if pr.ok else "DOWN"
    if args.json:
        clean_rows = [{k: v for k, v in r.items() if not k.startswith("_")} for r in rows]
        print(json.dumps(clean_rows, indent=2))
        return 0
    print("%-16s %-24s %-10s %-6s %-10s %-20s %-20s %-12s" % ("ALIAS", "HOSTNAME", "USER", "PORT", "KEY", "SOURCE", "TAGS", "PROBE"))
    for r in rows:
        source_name = Path(r["source_file"]).name if r.get("source_file") else "-"
        tags_text = ",".join(r.get("tags") or [])
        probe_text = r.get("_probe_text", "-")
        print("%-16s %-24s %-10s %-6s %-10s %-20s %-20s %-12s" % (
            r["alias"], r["hostname"] or "-", r["user"] or "-", r["port"] or "-", r["key_status"], source_name, tags_text, probe_text,
        ))
    return 0


def cmd_add(args) -> int:
    config_path = Path(args.config)
    identity = Path(args.identity_file) if args.identity_file else config_path.parent / ("%s_ed25519" % args.alias)
    identity_str = str(identity)

    if args.dry_run:
        print("Dry run - nothing written.")
        print("Host %s\nHostName %s\nPort %d\nUser %s\nIdentityFile %s\nIdentitiesOnly yes"
              % (args.alias, args.hostname, args.port, args.user, identity_str))
        return 0

    if not identity.exists() and not args.no_generate_key:
        _generate_key(identity, args.alias)
    elif not identity.exists():
        print("WARNING: identity file does not exist (will be flagged by doctor): %s" % identity_str)

    try:
        backup = add_host_to_config(config_path, args.alias, args.hostname, args.user, args.port, identity_str)
    except ValueError as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 1
    if backup:
        print("Config backup: %s" % backup)
    print("Added host '%s' to %s. Connect with: ssh %s" % (args.alias, config_path, args.alias))

    if args.test:
        print("Testing: ssh %s whoami" % args.alias)
        proc = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-F", str(config_path), args.alias, "whoami"])
        if proc.returncode != 0:
            print("ERROR: connection test failed (is the public key added on the server?)", file=sys.stderr)
            return 2
    return 0


def cmd_doctor(args) -> int:
    config_path = Path(args.config)
    parsed = _load(config_path)
    raw_text = config_path.read_text(encoding="utf-8-sig", errors="replace") if config_path.exists() else None
    kh_path = Path(args.known_hosts) if getattr(args, "known_hosts", None) else config_path.parent / "known_hosts"
    kh_text = kh_path.read_text(encoding="utf-8-sig", errors="replace") if kh_path.exists() else None
    findings = diagnose(parsed, raw_text=raw_text, config_dir=str(config_path.parent), known_hosts_text=kh_text)
    if os.name == "posix":
        perm_targets = [("config file", config_path)]
        if config_path.parent.name == ".ssh":
            perm_targets.append((".ssh directory", config_path.parent))
        for label, path in perm_targets:
            try:
                mode = path.stat().st_mode & 0o777
            except OSError:
                continue
            if mode & 0o077:
                findings.append(Finding("warning", "(config)", "%s has loose permissions (%s); expected owner-only access: %s" % (label, oct(mode), path)))
    errors = [f for f in findings if f.severity == "error"]
    warnings = [f for f in findings if f.severity == "warning"]
    if getattr(args, "json", False):
        print(json.dumps({
            "config": str(config_path),
            "errors": len(errors),
            "warnings": len(warnings),
            "findings": [{"severity": f.severity, "alias": f.alias, "message": f.message} for f in findings],
        }, indent=2))
        return 1 if (errors or (args.strict and warnings)) else 0
    for f in findings:
        print("%s %s: %s" % (f.severity, f.alias, f.message))
    print("\n%d host(s), %d error(s), %d warning(s)"
          % (len(concrete_aliases(parsed)), len(errors), len(warnings)))
    if errors or (args.strict and warnings):
        return 1
    return 0


def watch_loop(run_once, interval, iterations=None, sleep_fn=None, print_fn=print):
    """Repeat run_once every interval seconds until iterations reached or Ctrl+C."""
    if sleep_fn is None:
        sleep_fn = time.sleep
    count = 0
    try:
        while True:
            print_fn("--- check %s ---" % datetime.now(timezone.utc).isoformat())
            code = run_once()
            count += 1
            if iterations is not None and count >= iterations:
                return code
            sleep_fn(interval)
    except KeyboardInterrupt:
        print_fn("Watch stopped.")
        return 130


def cmd_check(args) -> int:
    if getattr(args, "watch", False):
        return watch_loop(lambda: _check_once(args), interval=args.interval, iterations=args.watch_iterations)
    return _check_once(args)


def _check_once(args) -> int:
    parsed = _load(Path(args.config))
    aliases: List[str] = list(args.hosts) if args.hosts else aliases_with_tags(parsed, parse_tag_filter(getattr(args, "tags", None)))
    if args.hosts and getattr(args, "tags", None):
        wanted = set(aliases_with_tags(parsed, parse_tag_filter(args.tags)))
        aliases = [a for a in aliases if a in wanted]
    if not aliases:
        print("No hosts found in %s" % args.config)
        return 1
    with ThreadPoolExecutor(max_workers=min(8, len(aliases))) as pool:
        reports = list(pool.map(lambda a: check_host(a, timeout=args.timeout, config_path=Path(args.config)), aliases))
    if args.json:
        print(json.dumps([
            {"alias": r.alias, "error": r.error, "os": r.os, "load1": r.load1,
             "mem_avail_pct": r.mem_avail_pct, "disk_pct": r.disk_pct,
             "failed_services": r.failed_services, "pending_updates": r.pending_updates,
             "ssh_fails_24h": r.ssh_fails_24h, "reboot_required": r.reboot_required, "elapsed_sec": r.elapsed_sec,
             "warnings": r.warnings}
            for r in reports
        ], indent=2))
    else:
        for r in reports:
            print(format_report(r))
    failed = sum(1 for r in reports if r.error)
    warned = sum(1 for r in reports if r.warnings)
    print("\n%d host(s): %d ok, %d with warnings, %d unreachable"
          % (len(reports), len(reports) - failed - warned, warned, failed))
    if failed or (args.strict and warned):
        return 1
    return 0


def cmd_exec(args) -> int:
    command: List[str] = list(args.command)
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        print("ERROR: no remote command given (use -- before the command)", file=sys.stderr)
        return 1
    proc = subprocess.run(["ssh", "-o", "BatchMode=yes", "-F", str(Path(args.config)), args.host] + command)
    return proc.returncode


def cmd_deploy_key(args) -> int:
    parsed = _load(Path(args.config))
    entry = entry_for_alias(parsed, args.alias)
    if entry is None:
        print("ERROR: no Host entry named %s" % args.alias, file=sys.stderr)
        return 1
    identity = args.identity_file or entry.get("IdentityFile")
    if not identity:
        print("ERROR: no IdentityFile configured for %s" % args.alias, file=sys.stderr)
        return 1
    pub = identity[:-4] if identity.endswith(".pub") else identity + ".pub"
    pub_path = Path(pub).expanduser()
    if not pub_path.exists():
        print("ERROR: public key not found: %s" % pub_path, file=sys.stderr)
        return 1
    print("Deploying %s to %s" % (pub_path, args.alias))
    proc = subprocess.run(["ssh-copy-id", "-i", str(pub_path), args.alias])
    return proc.returncode


BASH_COMPLETION = r"""# bash completion for vps-toolkit
_vps_toolkit() {
    local cur opts
    COMPREPLY=()
    cur="${COMP_WORDS[COMP_CWORD]}"
    opts="list add doctor check exec deploy-key completions export probe send fetch pick run show edit discover tunnel --help --version"
    if [[ ${COMP_WORDS[1]:-} == "check" ]]; then
        local hosts
        hosts=$(awk '/^[Hh]ost[ \t]+/ {for(i=2;i<=NF;i++) if($i !~ /[*?!]/) print $i}' ~/.ssh/config 2>/dev/null)
        COMPREPLY=( $(compgen -W "$hosts" -- "$cur") )
        return 0
    fi
    COMPREPLY=( $(compgen -W "$opts" -- "$cur") )
    return 0
}
complete -F _vps_toolkit vps-toolkit
"""

POWERSHELL_COMPLETION = r"""# PowerShell completion for vps-toolkit - dot-source or paste into $PROFILE
Register-ArgumentCompleter -CommandName vps-toolkit -ScriptBlock {
    param($wordToComplete, $commandAst, $cursorPosition)
    $commands = @("list", "add", "doctor", "check", "exec", "deploy-key", "completions", "export", "probe", "send", "fetch", "pick", "run", "show", "edit", "discover", "tunnel", "--help", "--version")
    $elements = @($commandAst.CommandElements | ForEach-Object { $_.Extent.Text })
    $candidates = $commands
    if ($elements.Count -ge 2 -and $elements[1] -eq "check") {
        $cfg = Join-Path $HOME ".ssh/config"
        $candidates = @()
        if (Test-Path $cfg) {
            foreach ($line in Get-Content $cfg) {
                if ($line -match "^Host\s+(.+)$") {
                    foreach ($tok in ($Matches[1] -split "\s+")) {
                        if ($tok -notmatch "[*?!]") { $candidates += $tok }
                    }
                }
            }
        }
    }
    $candidates | Where-Object { $_ -like "$wordToComplete*" } | ForEach-Object {
        [System.Management.Automation.CompletionResult]::new($_, $_, "ParameterValue", $_)
    }
}
"""


def cmd_completions(args) -> int:
    if args.shell == "bash":
        print(BASH_COMPLETION)
    elif args.shell == "powershell":
        print(POWERSHELL_COMPLETION)
    else:
        print("ERROR: unsupported shell: %s" % args.shell, file=sys.stderr)
        return 1
    return 0


def cmd_export(args) -> int:
    config_path = Path(args.config)
    _load(config_path)
    report = build_report(config_path, include_check=args.check, timeout=args.timeout)
    if args.format == "markdown":
        text = render_markdown(report)
    else:
        text = json.dumps(report, indent=2)
    if args.output:
        out = Path(args.output)
        out.write_text(text + "\n", encoding="utf-8")
        print("Report written: %s (%d host(s))" % (out, len(report["hosts"])))
    else:
        print(text)
    return 0


def cmd_probe(args) -> int:
    parsed = _load(Path(args.config))
    aliases = list(args.hosts) if args.hosts else aliases_with_tags(parsed, parse_tag_filter(getattr(args, "tags", None)))
    if args.hosts and getattr(args, "tags", None):
        wanted = set(aliases_with_tags(parsed, parse_tag_filter(args.tags)))
        aliases = [a for a in aliases if a in wanted]
    pairs = [(a, entry_for_alias(parsed, a)) for a in aliases]
    with ThreadPoolExecutor(max_workers=min(16, len(pairs) or 1)) as pool:
        results = list(pool.map(lambda pair: probe_entry(pair[0], pair[1], timeout=args.timeout), pairs))
    if args.json:
        print(json.dumps([
            {"alias": r.alias, "hostname": r.hostname, "port": r.port,
             "ok": r.ok, "latency_ms": r.latency_ms, "error": r.error}
            for r in results
        ], indent=2))
    else:
        for r in results:
            status = "UP  " if r.ok else "DOWN"
            detail = ("%.1f ms" % r.latency_ms) if r.ok else r.error
            print("%s %-16s %s:%d %s" % (status, r.alias, r.hostname, r.port, detail))
    down = sum(1 for r in results if not r.ok)
    print("\n%d host(s): %d up, %d down" % (len(results), len(results) - down, down))
    return 1 if (down and not args.no_fail) else 0


def _scp_base(args):
    return ["scp", "-o", "BatchMode=yes", "-F", str(Path(args.config))]


def cmd_send(args) -> int:
    local = Path(args.local_path)
    if not local.exists():
        print("ERROR: local path not found: %s" % local, file=sys.stderr)
        return 1
    remote = args.remote_path or local.name
    proc = subprocess.run(_scp_base(args) + [str(local), "%s:%s" % (args.alias, remote)])
    return proc.returncode


def cmd_fetch(args) -> int:
    remote_name = Path(args.remote_path).name or args.remote_path
    local = Path(args.local_path) if args.local_path else Path(remote_name)
    proc = subprocess.run(_scp_base(args) + ["%s:%s" % (args.alias, args.remote_path), str(local)])
    return proc.returncode


def choose_host(candidates, input_fn=input, print_fn=print):
    """Filter-and-select loop. Returns the chosen alias or None when quit/EOF."""
    current = list(candidates)
    while True:
        print_fn("Hosts:")
        for i, name in enumerate(current, 1):
            print_fn("  %d) %s" % (i, name))
        try:
            raw = input_fn("Type to filter, number to select, q to quit: ")
        except EOFError:
            return None
        q = (raw or "").strip()
        if q.lower() == "q":
            return None
        if q.isdigit():
            idx = int(q)
            if 1 <= idx <= len(current):
                return current[idx - 1]
            print_fn("Invalid number.")
            continue
        if q and q in current:
            return q
        filtered = [c for c in candidates if q.lower() in c.lower()] if q else list(candidates)
        if filtered:
            current = filtered
        else:
            print_fn("No matches.")


def cmd_pick(args) -> int:
    parsed = _load(Path(args.config))
    candidates = aliases_with_tags(parsed, parse_tag_filter(getattr(args, "tags", None)))
    if not candidates:
        print("ERROR: no hosts found", file=sys.stderr)
        return 1
    alias = choose_host(candidates)
    if alias is None:
        print("Cancelled.")
        return 130
    if args.dry_run:
        print("Selected: %s" % alias)
        print("Would run: ssh %s" % alias)
        return 0
    proc = subprocess.run(["ssh", "-F", str(Path(args.config)), alias])
    return proc.returncode


def cmd_run(args) -> int:
    command = list(args.command)
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        print("ERROR: no remote command given (use -- before the command)", file=sys.stderr)
        return 1
    config_path = Path(args.config)
    parsed = _load(config_path)
    if getattr(args, "hosts", None):
        aliases = parse_tag_filter(args.hosts)
        if getattr(args, "tags", None):
            wanted = set(aliases_with_tags(parsed, parse_tag_filter(args.tags)))
            aliases = [a for a in aliases if a in wanted]
    else:
        aliases = aliases_with_tags(parsed, parse_tag_filter(getattr(args, "tags", None)))
    if not aliases:
        print("ERROR: no hosts selected", file=sys.stderr)
        return 1

    def run_one(alias):
        try:
            proc = subprocess.run(
                ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-F", str(config_path), alias] + command,
                capture_output=True, text=True, timeout=args.timeout,
            )
            return {"alias": alias, "exit": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr}
        except subprocess.TimeoutExpired:
            return {"alias": alias, "exit": -1, "stdout": "", "stderr": "timeout after %ds" % args.timeout}
        except OSError as exc:
            return {"alias": alias, "exit": -1, "stdout": "", "stderr": str(exc)}

    with ThreadPoolExecutor(max_workers=min(16, len(aliases))) as pool:
        results = list(pool.map(run_one, aliases))
    if args.json:
        print(json.dumps(results, indent=2))
    else:
        for r in results:
            print("=== %s (exit %d) ===" % (r["alias"], r["exit"]))
            if r["stdout"]:
                print(r["stdout"], end="" if r["stdout"].endswith("\n") else "\n")
            if r["stderr"]:
                print(r["stderr"], end="" if r["stderr"].endswith("\n") else "\n", file=sys.stderr)
    ok = sum(1 for r in results if r["exit"] == 0)
    print("%d/%d host(s) succeeded" % (ok, len(results)))
    return 0 if ok == len(results) else 1


def cmd_show(args) -> int:
    config_path = Path(args.config)
    proc = subprocess.run(
        ["ssh", "-G", "-F", str(config_path), args.alias],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        if proc.stderr:
            print(proc.stderr, end="", file=sys.stderr)
        return proc.returncode
    effective = parse_effective_config(proc.stdout)
    if args.json:
        print(json.dumps(effective, indent=2, sort_keys=True))
    else:
        for key in sorted(effective):
            value = effective[key]
            if isinstance(value, list):
                for item in value:
                    print("%s %s" % (key, item))
            else:
                print("%s %s" % (key, value))
    return 0


def build_editor_command(editor: str, line_no: int, path) -> List[str]:
    name = Path(editor).name.lower()
    if name.endswith(".exe"):
        name = name[:-4]
    path_str = str(path)
    if name in ("code", "codium"):
        return [editor, "-g", "%s:%d" % (path_str, line_no)] if line_no else [editor, path_str]
    if name in ("vim", "nvim", "vi", "nano", "emacs") and line_no:
        return [editor, "+%d" % line_no, path_str]
    return [editor, path_str]


def cmd_edit(args) -> int:
    config_path = Path(args.config)
    parsed = _load(config_path)
    entry = entry_for_alias(parsed, args.alias)
    if entry is None:
        print("ERROR: no Host entry named %s" % args.alias, file=sys.stderr)
        return 1
    target = Path(entry.source_file) if getattr(entry, "source_file", "") else config_path
    editor = args.editor or os.environ.get("VISUAL") or os.environ.get("EDITOR") or ("notepad" if os.name == "nt" else "vi")
    proc = subprocess.run(build_editor_command(editor, entry.line_no, target))
    return proc.returncode


def cmd_discover(args) -> int:
    config_path = Path(args.config)
    parsed = _load(config_path)
    kh_path = Path(args.known_hosts) if getattr(args, "known_hosts", None) else config_path.parent / "known_hosts"
    if not kh_path.exists():
        print("ERROR: known_hosts not found: %s" % kh_path, file=sys.stderr)
        return 1
    text = kh_path.read_text(encoding="utf-8-sig", errors="replace")
    candidates = known_hosts_candidates(parsed, text)
    if args.json:
        print(json.dumps([{"host": h} for h in candidates], indent=2))
    else:
        if candidates:
            print("Hosts in known_hosts but not in %s:" % config_path)
            for h in candidates:
                print("  %s" % h)
            print("%d candidate(s). Add one with: vps-toolkit add <alias> --hostname <host>" % len(candidates))
        else:
            print("No new candidates: every known_hosts host is already in the config.")
    return 0


def cmd_tunnel(args) -> int:
    state_path = Path(args.state) if getattr(args, "state", None) else default_state_path()
    config_path = Path(args.config)
    action = getattr(args, "tunnel_action", None)
    if action == "start":
        if args.dynamic and args.remote_port is not None:
            print("ERROR: --dynamic takes no remote port", file=sys.stderr)
            return 1
        if not args.dynamic and args.remote_port is None:
            print("ERROR: remote_port is required unless --dynamic is given", file=sys.stderr)
            return 1
        try:
            record = start_tunnel(
                state_path, config_path, args.name, args.alias, args.local_port,
                remote_host=args.remote_host, remote_port=args.remote_port, dynamic=args.dynamic,
            )
        except (ValueError, RuntimeError) as exc:
            print("ERROR: %s" % exc, file=sys.stderr)
            return 1
        forward = "SOCKS" if record["dynamic"] else "%d -> %s:%d" % (record["local_port"], record["remote_host"], record["remote_port"])
        print("Tunnel %r started (pid %d): %s via %s" % (record["name"], record["pid"], forward, record["alias"]))
        return 0
    if action == "stop-all":
        stopped = stop_all_tunnels(state_path)
        if stopped:
            for r in stopped:
                print("Tunnel %r stopped (pid %d)" % (r["name"], r.get("pid") or 0))
        else:
            print("No tunnels recorded.")
        return 0
    if action == "prune":
        removed = prune_dead_tunnels(state_path)
        if removed:
            for r in removed:
                print("Pruned dead tunnel %r (pid %d)" % (r.get("name"), r.get("pid") or 0))
        else:
            print("No dead tunnels to prune.")
        return 0
    if action == "stop":
        try:
            record = stop_tunnel(state_path, args.name)
        except KeyError:
            print("ERROR: no tunnel named %r" % args.name, file=sys.stderr)
            return 1
        print("Tunnel %r stopped (pid %d)" % (record["name"], record.get("pid") or 0))
        return 0
    if action == "list":
        records = load_state(state_path)
        if args.json:
            for r in records:
                r["alive"] = pid_exists(int(r.get("pid") or 0))
            print(json.dumps(records, indent=2))
        elif records:
            for r in records:
                alive = pid_exists(int(r.get("pid") or 0))
                forward = "SOCKS %d" % r["local_port"] if r.get("dynamic") else "%d->%s:%s" % (r["local_port"], r.get("remote_host"), r.get("remote_port"))
                print("%-16s %-16s %-28s pid=%s %s" % (r.get("name"), r.get("alias"), forward, r.get("pid"), "alive" if alive else "DEAD"))
        else:
            print("No tunnels recorded.")
        return 0
    print("ERROR: tunnel action required (start|stop|list)", file=sys.stderr)
    return 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="vps-toolkit", description=__doc__)
    p.add_argument("--config", default=str(DEFAULT_CONFIG), help="path to ssh config (default: ~/.ssh/config)")
    p.add_argument("--version", action="store_true", help="print version and exit")
    sub = p.add_subparsers(dest="command")

    pl = sub.add_parser("list", help="list hosts from the ssh config")
    pl.add_argument("--json", action="store_true")
    pl.add_argument("--tags", action="append", default=None, help="only hosts with these tags (comma-separated, repeatable)")
    pl.add_argument("--probe", action="store_true", help="also TCP-probe every listed host in parallel")
    pl.add_argument("--probe-timeout", type=float, default=3.0)
    pl.set_defaults(func=cmd_list)

    pa = sub.add_parser("add", help="add a host (generates a key unless --no-generate-key)")
    pa.add_argument("alias")
    pa.add_argument("--hostname", required=True)
    pa.add_argument("--user", default="ubuntu")
    pa.add_argument("--port", type=int, default=22)
    pa.add_argument("--identity-file", default=None)
    pa.add_argument("--no-generate-key", action="store_true")
    pa.add_argument("--dry-run", action="store_true")
    pa.add_argument("--test", action="store_true", help="run ssh <alias> whoami afterwards")
    pa.set_defaults(func=cmd_add)

    pd = sub.add_parser("doctor", help="audit the ssh config for rot and breakage")
    pd.add_argument("--strict", action="store_true", help="also fail on warnings")
    pd.add_argument("--known-hosts", default=None, help="known_hosts file to cross-check (default: alongside the ssh config)")
    pd.add_argument("--json", action="store_true", help="print findings as JSON")
    pd.set_defaults(func=cmd_doctor)

    pc = sub.add_parser("check", help="health-check hosts over SSH (remote script, nothing installed)")
    pc.add_argument("hosts", nargs="*", help="aliases to check (default: all concrete hosts)")
    pc.add_argument("--tags", action="append", default=None, help="only hosts with these tags (comma-separated, repeatable)")
    pc.add_argument("--timeout", type=int, default=60)
    pc.add_argument("--json", action="store_true")
    pc.add_argument("--strict", action="store_true", help="exit 1 when any host has warnings")
    pc.add_argument("--watch", action="store_true", help="repeat the check every --interval seconds until Ctrl+C")
    pc.add_argument("--interval", type=int, default=60)
    pc.add_argument("--watch-iterations", type=int, default=None, help="stop after N iterations (default: forever)")
    pc.set_defaults(func=cmd_check)

    pe = sub.add_parser("exec", help="run a command on one host: exec <alias> -- <command...>")
    pe.add_argument("host")
    pe.add_argument("command", nargs=argparse.REMAINDER)
    pe.set_defaults(func=cmd_exec)

    pk = sub.add_parser("deploy-key", help="install the configured public key on a host (ssh-copy-id)")
    pk.add_argument("alias")
    pk.add_argument("--identity-file", default=None, help="key to deploy (default: the host IdentityFile from the config)")
    pk.set_defaults(func=cmd_deploy_key)

    pcomp = sub.add_parser("completions", help="print a shell completion script (bash or powershell)")
    pcomp.add_argument("shell", choices=["bash", "powershell"])
    pcomp.set_defaults(func=cmd_completions)

    pexp = sub.add_parser("export", help="write an inventory/doctor/health report as JSON or Markdown")
    pexp.add_argument("--output", "-o", default=None, help="output file (default: stdout)")
    pexp.add_argument("--format", choices=["json", "markdown"], default="json")
    pexp.add_argument("--check", action="store_true", help="also run live health checks and include them")
    pexp.add_argument("--timeout", type=int, default=60)
    pexp.set_defaults(func=cmd_export)

    pp = sub.add_parser("probe", help="TCP reachability probe for hosts (no SSH login)")
    pp.add_argument("hosts", nargs="*", help="aliases to probe (default: all concrete hosts)")
    pp.add_argument("--tags", action="append", default=None, help="only hosts with these tags (comma-separated, repeatable)")
    pp.add_argument("--timeout", type=float, default=3.0)
    pp.add_argument("--json", action="store_true")
    pp.add_argument("--no-fail", action="store_true", help="exit 0 even when hosts are down")
    pp.set_defaults(func=cmd_probe)

    psend = sub.add_parser("send", help="copy a local file to a host: send <alias> <local> [remote_path]")
    psend.add_argument("alias")
    psend.add_argument("local_path")
    psend.add_argument("remote_path", nargs="?", default=None)
    psend.set_defaults(func=cmd_send)

    pfetch = sub.add_parser("fetch", help="copy a remote file to here: fetch <alias> <remote_path> [local_path]")
    pfetch.add_argument("alias")
    pfetch.add_argument("remote_path")
    pfetch.add_argument("local_path", nargs="?", default=None)
    pfetch.set_defaults(func=cmd_fetch)

    ppick = sub.add_parser("pick", help="interactive host picker: type to filter, number to connect")
    ppick.add_argument("--tags", action="append", default=None, help="only hosts with these tags (comma-separated, repeatable)")
    ppick.add_argument("--dry-run", action="store_true", help="print the selected alias instead of connecting")
    ppick.set_defaults(func=cmd_pick)

    prun = sub.add_parser("run", help="run a command on many hosts in parallel: run --hosts a,b -- <command...>")
    prun.add_argument("--hosts", action="append", default=None, help="aliases, comma-separated (repeatable)")
    prun.add_argument("--tags", action="append", default=None, help="only hosts with these tags (comma-separated, repeatable)")
    prun.add_argument("--timeout", type=int, default=120)
    prun.add_argument("--json", action="store_true")
    prun.add_argument("command", nargs=argparse.REMAINDER)
    prun.set_defaults(func=cmd_run)

    pshow = sub.add_parser("show", help="effective config for an alias, as parsed by ssh -G")
    pshow.add_argument("alias")
    pshow.add_argument("--json", action="store_true")
    pshow.set_defaults(func=cmd_show)

    pedit = sub.add_parser("edit", help="open the config at a Host block in $EDITOR")
    pedit.add_argument("alias")
    pedit.add_argument("--editor", default=None, help="editor to use (default: $VISUAL/$EDITOR)")
    pedit.set_defaults(func=cmd_edit)

    pdisc = sub.add_parser("discover", help="list known_hosts hosts that are not in the config yet")
    pdisc.add_argument("--known-hosts", default=None, help="known_hosts file (default: alongside the ssh config)")
    pdisc.add_argument("--json", action="store_true")
    pdisc.set_defaults(func=cmd_discover)

    ptun = sub.add_parser("tunnel", help="manage SSH port forwards (start/stop/list)")
    ptun.add_argument("--state", default=None, help="tunnel state file (default: ~/.local/state/vps-toolkit/tunnels.json)")
    ptun.set_defaults(func=cmd_tunnel)
    tun_sub = ptun.add_subparsers(dest="tunnel_action")
    ptun_start = tun_sub.add_parser("start", help="start a tunnel")
    ptun_start.add_argument("name")
    ptun_start.add_argument("alias")
    ptun_start.add_argument("local_port", type=int)
    ptun_start.add_argument("remote_host", nargs="?", default="127.0.0.1")
    ptun_start.add_argument("remote_port", nargs="?", type=int, default=None)
    ptun_start.add_argument("--dynamic", action="store_true", help="SOCKS dynamic forward instead of -L")
    ptun_stop = tun_sub.add_parser("stop", help="stop a tunnel by name")
    ptun_stop.add_argument("name")
    ptun_list = tun_sub.add_parser("list", help="list recorded tunnels")
    tun_sub.add_parser("stop-all", help="stop every recorded tunnel")
    tun_sub.add_parser("prune", help="drop records whose pid is dead")
    ptun_list.add_argument("--json", action="store_true")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "version", False):
        print("vps-toolkit %s" % __version__)
        return 0
    func = getattr(args, "func", None)
    if func is None:
        parser.print_help()
        return 1
    return int(func(args))


if __name__ == "__main__":
    raise SystemExit(main())
