---
name: feedr
description: Fetch, OCR, and summarize configured web feeds with feedr (OpenRouter primary + agy fallback). Use when asked to run feedr, read latest feed summaries, switch feedr runtime or model, inspect feedr-output.toml, or troubleshoot feedr.timer and feedr-service.service.
---

# feedr

Run `feedr` on the host to fetch URLs (with `curl` or Playwright + Tesseract OCR) and summarize them with OpenRouter (`pi` runtime) and automatic `agy/gemini-4-hydrogen` fallback.

## Common Commands

```bash
# Run configured feeds now using ~/.config/feedr/config.toml
~/.local/bin/feedr

# Force Antigravity headless runtime or override model / effort
~/.local/bin/feedr --runtime agy --model agy/gemini-4-hydrogen --effort low

# Disable fallback for a single run
~/.local/bin/feedr --fallback-model ""

# Inspect HTTP service CLI options
~/.local/bin/feedr serve --help
```

## Key Paths

- Config: `~/.config/feedr/config.toml`
- Service token: `~/.config/feedr/service.token` (chmod `600`, Bearer token for Dockerized consumers)
- Service env: `~/.config/feedr/service.env` (add `OPENROUTER_API_KEY=...` here for systemd runs, then restart `feedr-service.service`)
- Latest scheduled output: `~/.local/state/feedr/feedr-output.toml`

## Schedule & Host HTTP Service

`install.sh` installs three user systemd unit files in `~/.config/systemd/user/`:

1. `feedr.timer` + `feedr.service`: runs standalone summaries 4x daily (`06:00`, `10:00`, `14:00`, `18:00` local time, `Persistent=true`).
2. `feedr-service.service`: runs `feedr serve --host 0.0.0.0 --port 8083` for LAN/Docker consumers (`GET /health`, authenticated `POST /run`).

```bash
# Check timer schedule and HTTP daemon health
systemctl --user list-timers feedr.timer
systemctl --user status feedr.timer feedr-service.service
journalctl --user -u feedr.service -u feedr-service.service -n 50 --no-pager
curl -fsS http://127.0.0.1:8083/health
```
