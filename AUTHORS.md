# Authors and contributions

This project was **not** written by a human alone. It was built by a human
maintainer directing an AI coding agent, end to end:

## Harun928 — maintainer, product owner

- Defined the problem from a real, broken multi-VPS SSH setup
- Provided the servers, the GitHub account and the access used to build,
  test and publish this project
- Decided the scope ("one real project, not five toy scripts"), reviewed
  the result and approved publication

## OpenCode AI agent (Muse Ember) — co-author, implementation

- Researched existing SSH-config and fleet-health tooling to decide what
  the tool needed (config-as-inventory, doctor checks, agentless parallel
  health checks, safe-edit rules)
- Designed and implemented the Python package, the remote health script,
  the CLI and the full test suite
- Ran the live verification against a real VPS (config doctor, SSH add/test
  round-trip, fleet check) and wrote this documentation

## How to credit this project

If you use or fork vps-toolkit, a fair attribution is:

> vps-toolkit by Harun928, created in collaboration with an AI coding
> agent (OpenCode / Muse Ember).
