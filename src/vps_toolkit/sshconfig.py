"""OpenSSH client config parsing, diagnosis and safe insertion.

The config file (~/.ssh/config) is the single source of truth: this module
never invents a parallel inventory format. It parses what OpenSSH would
parse, reports the breakage people actually hit (duplicate aliases, missing
or wrong-format key files, a wildcard block in the wrong place), and inserts
new Host blocks surgically — before a trailing ``Host *`` — with a backup.
"""
from __future__ import annotations

import os
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

_KEYVAL_RE = re.compile(r"^([A-Za-z][A-Za-z0-9]*)\s*(?:=\s*)?(.*)$")
_HOST_STAR_RE = re.compile(r"^\s*Host\s+\*\s*(?:#.*)?$")


@dataclass
class HostEntry:
    patterns: List[str]
    options: List[Tuple[str, str]] = field(default_factory=list)
    line_no: int = 0
    source_file: str = ""
    tags: List[str] = field(default_factory=list)

    @property
    def alias(self) -> str:
        return self.patterns[0] if self.patterns else ""

    def get(self, key: str, default: Optional[str] = None) -> Optional[str]:
        key = key.lower()
        for k, v in self.options:
            if k.lower() == key:
                return v
        return default

    def get_all(self, key: str) -> List[str]:
        key = key.lower()
        return [v for k, v in self.options if k.lower() == key]

    def is_wildcard(self) -> bool:
        return len(self.patterns) == 1 and self.patterns[0] == "*"


@dataclass
class ParsedConfig:
    global_options: List[Tuple[str, str]] = field(default_factory=list)
    entries: List[HostEntry] = field(default_factory=list)


@dataclass
class Finding:
    severity: str  # "error" | "warning" | "info"
    alias: str
    message: str


def parse_ssh_config_text(text: str) -> ParsedConfig:
    parsed = ParsedConfig()
    current: Optional[HostEntry] = None
    pending_tags: List[str] = []
    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            m = re.match(r"#\s*Tags:\s*(.+)$", line, re.IGNORECASE)
            if m:
                pending_tags = [tok for tok in re.split(r"[,\s]+", m.group(1).strip()) if tok]
            continue
        m = _KEYVAL_RE.match(line)
        if not m:
            continue
        key, value = m.group(1), m.group(2).strip()
        if key.lower() == "host":
            current = HostEntry(patterns=value.split(), line_no=lineno, tags=list(pending_tags))
            pending_tags = []
            parsed.entries.append(current)
        elif current is not None:
            current.options.append((key, value))
        else:
            parsed.global_options.append((key, value))
    return parsed


def parse_ssh_config_file(path: Path) -> ParsedConfig:
    text = Path(path).read_text(encoding="utf-8-sig", errors="replace")
    return parse_ssh_config_text(text)


def load_ssh_config(path, _depth=0, _seen=None) -> ParsedConfig:
    """Parse a config following Include directives (depth-limited, cycle-safe).

    Includes found before the first Host block contribute their hosts first
    (mirroring OpenSSH processing order); includes inside a block append
    after the main file entries. Each entry records its source_file.
    """
    path = Path(path)
    if _seen is None:
        _seen = set()
    try:
        resolved = str(path.resolve())
    except OSError:
        resolved = str(path)
    if _depth > 5 or resolved in _seen or not path.exists():
        return ParsedConfig()
    _seen.add(resolved)
    parsed = parse_ssh_config_file(path)
    result = ParsedConfig()
    result.global_options.extend(
        (k, v) for k, v in parsed.global_options if k.lower() != "include"
    )
    for entry in parsed.entries:
        entry.source_file = str(path)

    def include_tokens(pairs):
        toks = []
        for k, v in pairs:
            if k.lower() == "include":
                toks.extend(v.split())
        return toks

    def load_token(token):
        expanded = Path(token).expanduser()
        if not expanded.is_absolute():
            expanded = path.parent / expanded
        if "*" in token or "?" in token:
            if expanded.parent.exists():
                return [load_ssh_config(p, _depth + 1, _seen) for p in sorted(expanded.parent.glob(expanded.name))]
            return []
        return [load_ssh_config(expanded, _depth + 1, _seen)] if expanded.exists() else []

    for tok in include_tokens(parsed.global_options):
        for sub in load_token(tok):
            result.global_options.extend(sub.global_options)
            result.entries.extend(sub.entries)
    result.entries.extend(parsed.entries)
    for entry in parsed.entries:
        for tok in include_tokens(entry.options):
            for sub in load_token(tok):
                result.global_options.extend(sub.global_options)
                result.entries.extend(sub.entries)
    return result


def is_concrete_alias(pattern: str) -> bool:
    return "*" not in pattern and "?" not in pattern and not pattern.startswith("!")


def concrete_aliases(parsed: ParsedConfig) -> List[str]:
    out: List[str] = []
    for entry in parsed.entries:
        for pattern in entry.patterns:
            if is_concrete_alias(pattern) and pattern not in out:
                out.append(pattern)
    return out


def parse_effective_config(text: str) -> Dict[str, object]:
    """Parse `ssh -G` output. Repeated identityfile lines collect into a list."""
    out: Dict[str, object] = {}
    for line in text.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) != 2:
            continue
        key = parts[0].lower()
        value = parts[1].strip()
        if key == "identityfile":
            existing = out.setdefault(key, [])
            if isinstance(existing, list):
                existing.append(value)
        elif key not in out:
            out[key] = value
    return out


def parse_known_hosts_hosts(text) -> List[str]:
    """Concrete host tokens from known_hosts text (hashed/wildcard skipped, brackets/port stripped)."""
    out: List[str] = []
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if parts and parts[0].startswith("@"):
            parts = parts[1:]
        if not parts:
            continue
        for token in parts[0].split(","):
            host = token.strip()
            if host.startswith("[") and "]" in host:
                host = host[1:host.index("]")]
            if not host or host.startswith("|") or "*" in host or "?" in host:
                continue
            if host not in out:
                out.append(host)
    return out


def known_hosts_candidates(parsed: ParsedConfig, known_hosts_text) -> List[str]:
    """known_hosts hosts that are neither a config alias nor a configured HostName."""
    hostnames = {e.get("HostName") for e in parsed.entries if e.get("HostName")}
    aliases = set(concrete_aliases(parsed))
    return [h for h in parse_known_hosts_hosts(known_hosts_text) if h not in aliases and h not in hostnames]


def parse_tag_filter(values) -> List[str]:
    """Normalize tag filter arguments (string, or iterable of strings) to a tag list."""
    if not values:
        return []
    if isinstance(values, str):
        values = [values]
    out: List[str] = []
    for value in values:
        for tok in re.split(r"[,\s]+", str(value).strip()):
            if tok and tok not in out:
                out.append(tok)
    return out


def aliases_with_tags(parsed: ParsedConfig, wanted) -> List[str]:
    """Concrete aliases whose Host entry carries any of the wanted tags (case-insensitive)."""
    wanted_set = {w.lower() for w in parse_tag_filter(wanted)}
    if not wanted_set:
        return concrete_aliases(parsed)
    out: List[str] = []
    for entry in parsed.entries:
        entry_tags = {t.lower() for t in getattr(entry, "tags", [])}
        if entry_tags & wanted_set:
            for pattern in entry.patterns:
                if is_concrete_alias(pattern) and pattern not in out:
                    out.append(pattern)
    return out


def entry_for_alias(parsed: ParsedConfig, alias: str) -> Optional[HostEntry]:
    for entry in parsed.entries:
        if alias in entry.patterns:
            return entry
    return None


def find_duplicate_aliases(parsed: ParsedConfig) -> Dict[str, List[int]]:
    seen: Dict[str, List[int]] = {}
    for entry in parsed.entries:
        for pattern in entry.patterns:
            if is_concrete_alias(pattern):
                seen.setdefault(pattern, []).append(entry.line_no)
    return {a: lines for a, lines in seen.items() if len(lines) > 1}


def classify_key_file(path_str: str) -> str:
    """Return missing | unresolved-token | private-key | public-key | invalid-format | unreadable."""
    if "%" in path_str:
        return "unresolved-token"
    path = Path(os.path.expanduser(path_str))
    if not path.exists():
        return "missing"
    try:
        head = path.read_text(encoding="utf-8", errors="replace")[:4096]
    except OSError:
        return "unreadable"
    if "PRIVATE KEY-----" in head:
        return "private-key"
    stripped = head.lstrip()
    if stripped.startswith(("ssh-", "ecdsa-", "sk-")):
        return "public-key"
    return "invalid-format"


def diagnose(parsed: ParsedConfig, raw_text=None, config_dir=None, known_hosts_text=None) -> List[Finding]:
    findings: List[Finding] = []

    for alias, lines in find_duplicate_aliases(parsed).items():
        findings.append(Finding(
            "warning", alias,
            "alias is defined in multiple Host blocks (lines %s); "
            "for each option only the first matching block wins"
            % ", ".join(str(n) for n in lines),
        ))

    entries = parsed.entries
    for k, v in parsed.global_options:
        if k.lower() == "match":
            findings.append(Finding("warning", "(global)", "Match block present (%s); not evaluated semantically, review manually" % v))
    for idx, entry in enumerate(entries):
        if entry.is_wildcard() and idx != len(entries) - 1:
            findings.append(Finding(
                "warning", "*",
                "Host * is not the last block; options after it can be "
                "shadowed by options already set inside Host *",
            ))

    alias_set = set(concrete_aliases(parsed))
    for entry in entries:
        alias = entry.alias or "(no alias)"
        scope = "error" if entry.is_wildcard() else "warning"

        for k, v in entry.options:
            if k.lower() == "match":
                findings.append(Finding("warning", alias, "Match block present (%s); not evaluated semantically, review manually" % v))
        strict = entry.get("StrictHostKeyChecking")
        if strict and strict.lower() == "no":
            findings.append(Finding(
                scope, alias,
                "StrictHostKeyChecking=no disables host identity verification",
            ))

        fwd = entry.get("ForwardAgent")
        if entry.is_wildcard() and fwd and fwd.lower() == "yes":
            findings.append(Finding(
                "warning", alias,
                "ForwardAgent=yes on Host * lets any server you connect to use your keys",
            ))
        pj = entry.get("ProxyJump")
        if pj and pj.lower() != "none":
            for hop in pj.split(","):
                hop = hop.strip()
                if not hop or hop.lower() == "none":
                    continue
                hostpart = hop.split("@")[-1].split(":")[0].strip("[]")
                if hostpart == alias:
                    findings.append(Finding("error", alias, "ProxyJump points to itself"))
                elif hostpart not in alias_set and "." not in hostpart and hostpart != "localhost":
                    findings.append(Finding(
                        "warning", alias,
                        "ProxyJump refers to undefined alias %r (not defined in this config)" % hostpart,
                    ))

        if not entry.is_wildcard():
            if not entry.get("HostName"):
                findings.append(Finding(
                    "warning", alias, "no HostName set; OpenSSH will use the alias itself as hostname",
                ))
            port = entry.get("Port")
            if port is not None:
                try:
                    p = int(port)
                    if not (1 <= p <= 65535):
                        raise ValueError
                except ValueError:
                    findings.append(Finding("error", alias, "invalid Port value: %r" % port))

        for key_path in entry.get_all("IdentityFile"):
            kind = classify_key_file(key_path)
            if kind == "missing":
                findings.append(Finding("error", alias, "IdentityFile not found: %s" % key_path))
            elif kind == "public-key":
                findings.append(Finding(
                    "error", alias,
                    "IdentityFile points to a public key, not a private key: %s" % key_path,
                ))
            elif kind == "invalid-format":
                findings.append(Finding(
                    "error", alias,
                    "IdentityFile exists but is not a private key (invalid format): %s" % key_path,
                ))
            elif kind == "unreadable":
                findings.append(Finding("error", alias, "IdentityFile cannot be read: %s" % key_path))

            if kind == "private-key" and os.name == "posix":
                expanded = Path(os.path.expanduser(key_path))
                try:
                    mode = expanded.stat().st_mode & 0o077
                except OSError:
                    mode = 0
                if mode:
                    findings.append(Finding(
                        "warning", alias,
                        "IdentityFile has loose permissions (%s); run: chmod 600 %s"
                        % (oct(expanded.stat().st_mode & 0o777), key_path),
                    ))

    jump_graph = {}
    for entry in entries:
        pj = entry.get("ProxyJump")
        if not pj or entry.is_wildcard() or pj.lower() == "none":
            continue
        targets = []
        for hop in pj.split(","):
            hop = hop.strip()
            if not hop or hop.lower() == "none":
                continue
            hostpart = hop.split("@")[-1].split(":")[0].strip("[]")
            if hostpart in alias_set:
                targets.append(hostpart)
        if entry.alias:
            jump_graph[entry.alias] = targets
    visited = set()
    stack = []

    def visit(node):
        if node in stack:
            cycle = stack[stack.index(node):] + [node]
            findings.append(Finding("error", node, "ProxyJump loop detected: %s" % " -> ".join(cycle)))
            return
        if node in visited:
            return
        visited.add(node)
        stack.append(node)
        for nxt in jump_graph.get(node, []):
            visit(nxt)
        stack.pop()

    for node in list(jump_graph):
        visit(node)

    if known_hosts_text is not None:
        known_hostnames = {e.get("HostName") for e in entries if e.get("HostName")}
        seen_kh = set()
        for raw_line in known_hosts_text.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split()
            if parts and parts[0].startswith("@"):
                parts = parts[1:]
            if not parts:
                continue
            for token in parts[0].split(","):
                host = token.strip()
                if host.startswith("[") and "]" in host:
                    host = host[1:host.index("]")]
                if not host or host.startswith("|") or "*" in host or "?" in host:
                    continue
                if host in seen_kh:
                    continue
                seen_kh.add(host)
                if host not in alias_set and host not in known_hostnames:
                    findings.append(Finding(
                        "info", "(known_hosts)",
                        "known_hosts entry for %s has no matching Host block or HostName in this config" % host,
                    ))

    if raw_text is not None and "\r\n" in raw_text:
        findings.append(Finding(
            "warning", "(config)",
            "config uses CRLF line endings; some parsers and tools expect LF only",
        ))
    if raw_text is not None:
        include_sources = [("(global)", v) for k, v in parsed.global_options if k.lower() == "include"]
        for entry in entries:
            for k, v in entry.options:
                if k.lower() == "include":
                    include_sources.append((entry.alias or "(no alias)", v))
        for alias_name, value in include_sources:
            for token in value.split():
                expanded = Path(token).expanduser()
                if not expanded.is_absolute():
                    base_dir = Path(config_dir).expanduser() if config_dir else (Path.home() / ".ssh")
                    expanded = base_dir / expanded
                if "*" in token or "?" in token:
                    matches = list(expanded.parent.glob(expanded.name)) if expanded.parent.exists() else []
                else:
                    matches = [expanded] if expanded.exists() else []
                if not matches:
                    findings.append(Finding(
                        "warning", alias_name,
                        "Include pattern matches no files: %s" % token,
                    ))
    return findings


def render_host_block(alias: str, hostname: str, user: str, port: int, identity_file: str) -> List[str]:
    return [
        "Host %s" % alias,
        "HostName %s" % hostname,
        "Port %d" % port,
        "User %s" % user,
        "IdentityFile %s" % identity_file,
        "IdentitiesOnly yes",
    ]


def insert_host_block(lines: List[str], block: List[str]) -> List[str]:
    """Insert block before the first Host * line, else append. Returns new lines."""
    star_idx = None
    for i, line in enumerate(lines):
        if _HOST_STAR_RE.match(line):
            star_idx = i
            break
    insertion = [""] + list(block) + [""]
    if star_idx is None:
        out = list(lines)
        while out and out[-1] == "":
            out.pop()
        return out + insertion
    return lines[:star_idx] + insertion + lines[star_idx:]


def add_host_to_config(
    config_path: Path,
    alias: str,
    hostname: str,
    user: str,
    port: int,
    identity_file: str,
    backup: bool = True,
) -> Optional[Path]:
    """Add a Host block. Raises ValueError on duplicate alias. Returns backup path or None."""
    config_path = Path(config_path)
    lines: List[str] = []
    if config_path.exists():
        text = config_path.read_text(encoding="utf-8-sig", errors="replace")
        lines = text.splitlines()
        parsed = parse_ssh_config_text(text)
        if alias in concrete_aliases(parsed) or entry_for_alias(parsed, alias) is not None:
            raise ValueError("Host '%s' already exists in %s" % (alias, config_path))

    backup_path: Optional[Path] = None
    if backup and config_path.exists():
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup_path = config_path.with_name(config_path.name + ".bak-" + stamp)
        shutil.copy2(config_path, backup_path)

    block = render_host_block(alias, hostname, user, port, identity_file)
    new_lines = insert_host_block(lines, block)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    return backup_path
