# Roadmap

Working queue for vps-toolkit. Items are picked up in order; checked items shipped.

- [x] 0.1.0 - list / add / doctor / fleet check / exec
- [x] 0.2.0 - doctor CRLF + Include checks, deploy-key
- [x] 0.3.0 - bash / PowerShell completions
- [x] 0.4.0 - Follow `Include` directives in list/check/doctor, with per-host source file
- [ ] Match-block awareness in doctor (flag Match blocks for manual review)
- [ ] `export` command: inventory + doctor findings + last health snapshot as one JSON/Markdown report
- [ ] Per-host elapsed time and slow-host flag in `check`
- [ ] Tags via `# Tags:` comments above Host entries, usable as check/exec filters
