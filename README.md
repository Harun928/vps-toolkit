# vps-toolkit

> **Authorship — please read:** This project was created by **Harun928**
> together with an **AI coding agent** (running in [OpenCode](https://opencode.ai),
> Muse Ember). Harun928 directed the work, provided the servers, accounts and
> access, and approved the result. The agent researched the problem,
> implemented the code, wrote the tests and documentation, and ran the live
> verification. **This was not written by a human alone** — see
> [AUTHORS.md](AUTHORS.md) for the full breakdown.

Manage a small fleet of VPS hosts through your **existing** `~/.ssh/config` —
no new inventory database, no agent installed on the servers:

```console
$ vps-toolkit list
$ vps-toolkit doctor
$ vps-toolkit check            # health of every host, in parallel
$ ssh vps5                     # ...and connect as before
```

## Why this exists

With a handful of cheap VPSes the SSH config quietly becomes the inventory
system of record — and it rots: aliases pointing at dead servers, duplicate
`Host` blocks where only the first match wins, and `IdentityFile` entries
pointing at missing files or at a file that is not a private key at all
(sometimes even the `.pub` file), which fails with a useless
`Permission denied (publickey)`.

This tool grew out of exactly that situation: a real config with several
`vpsN` aliases where one entry could not connect because its key file was in
the wrong format, and checking the health of each box meant five separate
manual SSH sessions. The design follows what the established tools in this
space converged on:

- **`~/.ssh/config` is the single source of truth** — no parallel YAML/DB
  inventory to keep in sync (the approach of sshup, sshc and similar tools).
- **A read-only doctor pass** over the config: duplicates, missing/invalid
  keys, wildcard ordering, dangerous options (ssh-config-doctor style).
- **Agentless fleet health checks** over plain SSH, one round-trip per host,
  in parallel, with thresholds (disk > 85%, RAM available < 10%, failed
  services, SSH brute-force attempts, pending updates, reboot-required).
- **Safe edits**: timestamped backup before every write, duplicate aliases
  refused, new blocks inserted before a trailing `Host *`.

## Install

Requires Python 3.9+ and an OpenSSH client (`ssh`, `ssh-keygen`) on PATH.
No third-party dependencies — standard library only.

```bash
# from a clone (recommended: pipx, or a venv - very old system
# pip/setuptools versions may not understand PEP 621 metadata):
pipx install .
pip install .

# or run it straight from the source tree:
PYTHONPATH=src python -m vps_toolkit --help
```

## Commands

### `list` — what do I have?

```console
$ vps-toolkit list
ALIAS            HOSTNAME                 USER       PORT   KEY
vps1             203.0.113.1              ubuntu     22     private-key
vps5             203.0.113.5              ubuntu     22     invalid-format
```

`--json` prints the same rows as JSON for scripting. `--probe` additionally TCP-probes every listed host in parallel and adds a PROBE column (also included in the JSON rows).

### `add` — add a host properly

```console
$ vps-toolkit add vps6 --hostname 203.0.113.6 --user ubuntu --test
```

Generates `~/.ssh/<alias>_ed25519` when no `--identity-file` is given and
prints the public key to install on the server, backs the config up, and
refuses to clobber an existing alias. `--dry-run` previews the block.

### `doctor` — find the rot

```console
$ vps-toolkit doctor
error vps5: IdentityFile exists but is not a private key (invalid format): C:\...\key5.key
warning vps2: alias is defined in multiple Host blocks (lines 8, 22); ...
5 host(s), 1 error(s), 1 warning(s)
```

Checks: duplicate aliases, missing / non-private / unreadable `IdentityFile`s,
loose key permissions (POSIX), invalid ports, missing `HostName`,
`StrictHostKeyChecking=no`, `ForwardAgent=yes` on `Host *`, and a `Host *`
block that is not last. It also warns on CRLF line endings, on `Include` patterns that match no files, and flags every `Match` block for manual review (Match semantics are not evaluated). ProxyJump hops are checked for undefined aliases, self-jumps and loops. known_hosts entries with no matching Host block or HostName are reported as informational stale entries. On POSIX, loose permissions on the config file (and the .ssh directory) are also flagged. `--json` emits the findings as JSON for CI tooling. Exit code is non-zero on errors (`--strict` also
fails on warnings) so it can run in CI or a cron job.

### `check` — fleet health, one command

```console
$ vps-toolkit check
OK   vps1  os=Ubuntu 24.04 LTS load=0.12 mem_avail=71% disk=42% failed=0 pending=3 ssh_fails24h=2
WARN vps5  os=Ubuntu 22.04.5 LTS load=0.40 mem_avail=8% disk=91% failed=1 pending=77 ssh_fails24h=120
     - memory available below 10% (8%)
     - root disk above 85% (91%)
     - 1 failed systemd service(s)
     - 120 failed SSH password attempts in 24h

2 host(s): 1 ok, 1 with warnings, 0 unreachable
```

`check --watch --interval 300` repeats the whole fleet check every interval seconds until Ctrl+C (exit 130). `check` also reports per-host elapsed time and flags responses slower than 20 seconds as slow. Hosts are checked **in parallel** (one unreachable host never blocks the
others), nothing is installed on the remote side — a small read-only bash
script is piped over `ssh ... bash -s`. `--json` and `--strict` are supported.

### `exec` — one command, one host

```console
$ vps-toolkit exec vps5 -- journalctl -u ssh -n 20 --no-pager
```

### `deploy-key` - install the key on a new server

```console
$ vps-toolkit deploy-key vps6
```

Runs `ssh-copy-id` with the `IdentityFile` configured for that host, so the
public key lands in the server authorized_keys without you typing the
`-i` flag by hand. (Requires `ssh-copy-id` on PATH; common on Linux/macOS.)

### Shell completions

```console
$ vps-toolkit completions bash >> ~/.bash_completion
$ vps-toolkit completions powershell >> $PROFILE
```

After sourcing, subcommands complete with Tab, and after `check` your host
aliases from ~/.ssh/config complete too.

### `export` - one report file for your fleet

```console
$ vps-toolkit export --check --format markdown --output report.md
$ vps-toolkit export --output report.json
```

Writes the inventory (with per-host source file and key status), the doctor
findings, and - with `--check` - a live health snapshot per host, as JSON
(default) or Markdown, to a file or stdout. Handy for attaching to a ticket
or diffing your fleet over time.

### Tags

Put a `# Tags:` comment directly above a Host block to group hosts:

```console
# Tags: prod, web
Host web1
```

Then filter with comma-separated, repeatable `--tags`:

```console
$ vps-toolkit list --tags prod,web
$ vps-toolkit check --tags prod
```

Tags are case-insensitive and also appear in `list --json` and `export` reports.

### `probe` - is the SSH port even answering?

```console
$ vps-toolkit probe
UP   vps1             203.0.113.1:22 12.4 ms
DOWN vps5             203.0.113.5:22 timed out
```

Plain TCP connect to each host HostName:Port, in parallel, with latency.
No SSH login and no key needed - it separates "server/network down" from
"server up but auth failing" in one step. Exit code is non-zero when any
host is down (`--no-fail` to override). Supports `--tags` and `--json`.

### `send` / `fetch` - copy files using the configured identity

```console
$ vps-toolkit send vps5 ./app.tar.gz /tmp/
$ vps-toolkit fetch vps5 /var/log/app.log ./app.log
```

Thin, predictable wrappers around `scp` that always use BatchMode and the
ssh config you pointed the tool at (`-F`), so the configured IdentityFile
and every other per-host option apply exactly as they do for `ssh <alias>`.

### `pick` - interactive host picker

```console
$ vps-toolkit pick
Hosts:
  1) vps1
  2) vps5
Type to filter, number to select, q to quit: vps
1
ssh vps1   # connects
```

A dependency-free filter-and-select loop (no curses, works in any terminal,
including over a plain ssh session): type to narrow the list, enter a number
or the exact alias to connect, `q` to quit. `--dry-run` prints the selection
instead of connecting; `--tags` restricts the candidate list.

### `run` - the same command on many hosts, in parallel

```console
$ vps-toolkit run --hosts vps1,vps5 -- uptime
$ vps-toolkit run --tags prod -- systemctl restart app
```

Runs the command over SSH on every selected host at once (bounded
parallelism, per-host timeout), prints each host output under its alias,
summarizes how many succeeded, and exits non-zero if any host failed.
`--json` emits machine-readable results for scripting. Selection is by
`--hosts`, `--tags`, or all concrete hosts in the config.

### `show` / `edit` - see and change exactly what ssh sees

```console
$ vps-toolkit show vps5 --json     # effective config from `ssh -G`
$ vps-toolkit edit vps5            # opens $EDITOR at the Host block
```

`show` prints the options OpenSSH itself resolves for an alias (hostname,
user, port, identity files, proxyjump and everything else), which is the
fastest way to debug why a connection behaves unexpectedly. `edit` opens
the file that actually contains the Host block (including included files)
at the right line, honoring `$VISUAL`/`$EDITOR` (line-jump syntax for
vim/nano/emacs/code style editors).

### `discover` - hosts you connected to but never aliased

```console
$ vps-toolkit discover
Hosts in known_hosts but not in ~/.ssh/config:
  198.51.100.9
1 candidate(s). Add one with: vps-toolkit add <alias> --hostname <host>
```

Cross-checks known_hosts against the config aliases and HostNames and
lists concrete hosts that have no Host block yet (hashed entries are
skipped). `--known-hosts` overrides the file location; `--json` supported.

### `tunnel` - SSH forwards you can manage

```console
$ vps-toolkit tunnel start web vps5 8080 127.0.0.1 80
$ vps-toolkit tunnel start socks vps5 1080 --dynamic
$ vps-toolkit tunnel list
$ vps-toolkit tunnel stop web
```

Starts `ssh -N` forwards (local `-L` or SOCKS `-D`) with
ExitOnForwardFailure, records pid/port/alias in a small JSON state file
(`~/.local/state/vps-toolkit/tunnels.json`, override with `--state`), and
`stop` terminates the recorded pid, `stop-all` stops every recorded tunnel, `prune` drops records whose pid is dead, and `list` shows alive/dead status per pid.

## Safety properties

- Config edits are preceded by a timestamped backup (`config.bak-YYYYMMDD-HHMMSS`).
- Duplicate aliases are refused instead of silently shadowed.
- New blocks are inserted **before** `Host *`, matching OpenSSH's
  first-match-wins semantics.
- Private key files are never read beyond a header check (`PRIVATE KEY-----`)
  used to classify the file; no key material is copied, printed or stored.
- All SSH runs use `BatchMode=yes`: the tool never prompts for passwords and
  never hangs waiting for input.

## Limitations

- `Include` directives are followed for list/check/doctor (`add` writes to
  the main config file), and `Match` blocks are not evaluated semantically.
- Pending-update counting uses `apt` where available.
- Health thresholds are fixed constants (see `health.py`), chosen for small
  VPSes; adjust them in code if your fleet needs different ones.

## Changelog

### 0.2.0
- doctor: warn on CRLF line endings and on `Include` patterns matching no files
- new `deploy-key` command wrapping ssh-copy-id with the configured IdentityFile

## Changelog

### 0.3.0
- new `completions` command printing bash / PowerShell completion scripts
  (check completes host aliases from your ssh config)
- ROADMAP.md added as the public work queue

## Changelog

### 0.4.0
- Follow `Include` directives in list/check/doctor, cycle-safe and
  depth-limited; each host remembers its source file (shown in `list`)

## Changelog

### 0.5.0
- doctor: flag `Match` blocks (global and per-host) for manual review

## Changelog

### 0.6.0
- new `export` command: inventory + doctor findings + optional live health
  snapshot as a JSON or Markdown report file

## Changelog

### 0.7.0
- `check` reports per-host elapsed time and flags slow responses (> 20s)

## Changelog

### 0.8.0
- `# Tags:` comments above Host blocks, with `--tags` filters on list/check
  and tags included in list/export output

## Changelog

### 0.9.0
- new `probe` command: parallel TCP reachability + latency per host,
  no SSH login required

## Changelog

### 1.0.0
- First stable release. Feature set: list / add / doctor / check / exec /
  deploy-key / completions / export / probe, Include following, Tags,
  CRLF + Match awareness in doctor, per-host elapsed/slow flags in check.

## Changelog

### 1.1.0
- doctor: ProxyJump sanity - undefined jump aliases, self-jumps and
  ProxyJump loops are now reported

## Changelog

### 1.2.0
- doctor: informational stale known_hosts entries (no matching Host block
  or HostName); hashed entries are skipped, `--known-hosts` sets the path

## Changelog

### 1.3.0
- new `send` / `fetch` commands wrapping scp with the configured identity

## Changelog

### 1.4.0
- new `pick` command: interactive filter-and-select host picker
- completion scripts now list every subcommand

## Changelog

### 1.5.0
- new `run` command: parallel fleet-wide command execution with per-host
  timeout, JSON output and aggregate exit code

## Changelog

### 1.6.0
- new `show` command (effective config via `ssh -G`, JSON or text)
- new `edit` command (open the config at a Host block in $EDITOR)

## Changelog

### 1.7.0
- new `discover` command: known_hosts hosts not yet defined in the config

## Changelog

### 1.8.0
- new `tunnel` command group: start/stop/list SSH local and SOCKS forwards
  with a JSON state file and pid tracking

## Changelog

### 1.9.0
- `tunnel stop-all` and `tunnel prune` for bulk cleanup of forwards

## Changelog

### 1.10.0
- doctor: warn on loose POSIX permissions of the config file and .ssh directory

## Changelog

### 1.11.0
- `check --watch` mode: repeat fleet checks on an interval until Ctrl+C

## Changelog

### 1.12.0
- `list --probe`: reachability and latency column in inventory output,
  included in `--json` rows as well

## Changelog

### 1.13.0
- `doctor --json`: machine-readable findings for CI pipelines

## Development

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

## Authors & AI assistance

See [AUTHORS.md](AUTHORS.md). In short: initiated, directed and published by
**Harun928**, researched, implemented, tested and documented with the
autonomous assistance of an **AI coding agent in OpenCode (Muse Ember)**.
Credit belongs to the human maintainer for the product decisions and access,
and the AI agent is credited openly as co-author of the implementation —
this repository does not pretend a human wrote every line alone.

## License

MIT — Copyright (c) 2026 Harun928 (see [LICENSE](LICENSE)).
