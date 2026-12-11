# Roadmap

Working queue for vps-toolkit. Items are picked up in order; checked items shipped.

- [x] 0.1.0 - list / add / doctor / fleet check / exec
- [x] 0.2.0 - doctor CRLF + Include checks, deploy-key
- [x] 0.3.0 - bash / PowerShell completions
- [x] 0.4.0 - Follow `Include` directives in list/check/doctor, with per-host source file
- [x] 0.5.0 - Match-block awareness in doctor (flagged for manual review)
- [x] 0.6.0 - `export` command (JSON/Markdown report, optional live health snapshot)
- [x] 0.7.0 - Per-host elapsed time and slow-host flag in `check`
- [x] 0.8.0 - Tags via `# Tags:` comments above Host entries, filterable in list/check and shown in export
- [x] 0.9.0 - `probe` command: parallel TCP reachability and latency without SSH login

## Next candidates

- [x] 1.1.0 - Doctor: ProxyJump chain sanity (undefined aliases, self-jumps, loops)
- [x] 1.2.0 - Doctor: stale known_hosts entries reported as info
- [x] 1.3.0 - `send` / `fetch` commands wrapping scp with the configured identity
- [x] 1.4.0 - Interactive host picker (`pick`: type-to-filter, number-to-connect, no curses)
- [x] 1.5.0 - `run` command: parallel fleet-wide execution with timeouts and JSON output

## Next candidates

- [x] 1.6.0 - `show` command: effective config for an alias as parsed by `ssh -G`
- [x] 1.6.0 - `edit` command: open the config at a Host block in $EDITOR
- [x] 1.7.0 - `discover` command: known_hosts candidates not yet in the config
- [x] 1.8.0 - `tunnel` command: start/stop/list SSH local forwards with a pidfile

## Next candidates

- [x] 1.9.0 - `tunnel stop-all` and pruning of dead tunnel records
- [x] 1.11.0 - `check --watch` mode (repeat fleet check every N seconds until Ctrl+C)
- [x] 1.12.0 - `list --probe`: reachability column in inventory output
- [x] 1.13.0 - `doctor --json` for CI pipelines
- [x] 1.10.0 - doctor: ssh config file permission check on POSIX
- [ ] `discover` command: known_hosts candidates not yet in the config
