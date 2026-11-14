---
name: agedashi
description: >-
  Read and write features on the Agedashi home dashboard.
  Use this skill whenever an agent needs to inspect telemetry (weather forecast, solar generation,
  battery SOC, house load, A/C recommendations, tropical storms), set or clear the announcement
  banner, schedule or query calendar events, configure display screen timings, or trigger dashboard updates
  via the companion CLI or LAN HTTP API.
---

# Agedashi Dashboard Skill

The **Agedashi** dashboard is a wall-mounted information display for an in-home Samsung Galaxy tablet powered by a Raspberry Pi (Model B). The Raspberry Pi serves static web assets, runs scheduled telemetry jobs (`fetch.py`), and hosts a LAN admin server (`serve.py`).

This skill enables agents to **read** all dashboard telemetry and **write** live updates using either the bundled companion CLI ([scripts/agedashi.py](./scripts/agedashi.py)) or the LAN HTTP API.

---

## 1. Quick Capabilities Overview

| Dashboard Feature | Read Capability | Write Capability |
|---|---|---|
| **Overview & Status** | Full telemetry summary (`weather`, `solar`, `aircon`, `storms`, `events`, `message`, `timings`) | Trigger instant refresh (`fetch.py`) |
| **Weather & Storms** | Current temp/conditions, 3-day forecast (gusts, rain, solar irradiance), tropical storm alerts | N/A (sourced from Open-Meteo & GDACS) |
| **Solar & Inverter** | Battery SOC %, PV kW, house load kW, battery flow kW, today's kWh harvest | Update inverter IP, Modbus unit ID, and A/C thresholds |
| **A/C Recommendation** | Recommendation state (`GO` / `WAIT`) and decision reason | Threshold tuning (`ac_min_soc`, `ac_charge_ratio`, etc.) |
| **Banner Announcement**| Current announcement text and UTC expiry | Set announcement text (max 200 chars), set expiry, or clear message |
| **Calendar & Events**  | Query upcoming events in local timezone, check monthly grid events | Schedule timed / all-day events, delete by UID, prune expired |
| **Display Timings**    | Inspect active per-screen display durations | Set durations in seconds for Home and screensaver panels |
| **Photo Slideshow**    | List uploaded slideshow photos | Upload / delete JPEG slideshow photos |

---

## 2. Using the Companion CLI (`scripts/agedashi.py`)

The bundled script [scripts/agedashi.py](./scripts/agedashi.py) automatically works in:
- **Local Mode** (default): Directly reads/writes `data.json`, `message.json`, `config.json`, `agent.ics`, and runs `fetch.py`.
- **Remote Mode**: Connects across the LAN when `--url http://<dashboard_ip>` (or `AGEDASHI_URL`) is supplied.

Add `--json` to any command for clean machine-readable JSON output.

### 2.1 Reading Dashboard Telemetry

#### Full Status Summary
```bash
python3 skills/agedashi/scripts/agedashi.py status
# Machine-readable:
python3 skills/agedashi/scripts/agedashi.py --json status
```
Outputs current updated timestamp, weather conditions, 3-day forecast, solar battery SOC and flow, A/C recommendation verdict, active storm warnings, top banner announcement, and upcoming calendar events.

#### Weather Forecast
```bash
python3 skills/agedashi/scripts/agedashi.py weather
```
Displays current temperature, WMO sky condition, cloud cover, day/night flag, and 3-day forecast table with min/max temperatures, precipitation sum (mm), wind gusts (km/h), and conditions.

#### Solar & A/C Status
```bash
python3 skills/agedashi/scripts/agedashi.py solar
```
Displays battery SOC %, charging/discharging flow (kW), solar PV generation (kW), current house load (kW), today's total harvest (kWh), and the air-conditioner recommendation verdict (`GO` or `WAIT`) with human-readable rationale.

---

### 2.2 Writing Updates to the Dashboard

#### Announcement Banner Message
Update or clear the prominent top banner across the dashboard:
```bash
# Set an urgent announcement (with optional local expiry)
python3 skills/agedashi/scripts/agedashi.py message set "Plumber arriving at 14:00" --expires 2026-11-07T14:00

# Get current announcement
python3 skills/agedashi/scripts/agedashi.py message get

# Clear announcement banner
python3 skills/agedashi/scripts/agedashi.py message clear
```

#### Calendar Events
Schedule events to display in the tablet's **Next up** list and calendar grid in **palette green (`#3AB795`)**:
```bash
# Add a timed event
python3 skills/agedashi/scripts/agedashi.py events add \
  --title "Dentist appointment" \
  --date 2026-11-12 \
  --time 14:30 \
  --duration 60 \
  --note "Routine checkup"

# Add an all-day event (e.g. school inset day, bin collection)
python3 skills/agedashi/scripts/agedashi.py events add \
  --title "Community Inset Day" \
  --date 2026-11-15 \
  --note "School closed"

# List upcoming scheduled events in local timezone
python3 skills/agedashi/scripts/agedashi.py events list

# Delete an event by its UID
python3 skills/agedashi/scripts/agedashi.py events delete --uid "<uid>@agedashi"

# Prune events older than 30 days
python3 skills/agedashi/scripts/agedashi.py events prune
```

#### Display Timings (Screensaver & Home)
Control how long screens remain visible before cycling:
```bash
# View active screen durations
python3 skills/agedashi/scripts/agedashi.py timings get

# Set Home to 300s, Date & Time to 20s, skipping Weather and Photos (0 disables a screen)
python3 skills/agedashi/scripts/agedashi.py timings set --dash 300 --date 20 --weather 0 --photo 0
```

#### Immediate Refresh / Sync
Force `fetch.py` to poll inverter, weather, and calendar sources immediately:
```bash
python3 skills/agedashi/scripts/agedashi.py refresh

# For offline testing / development simulation:
python3 skills/agedashi/scripts/agedashi.py refresh --mock
```

---

## 3. Remote HTTP API Mode

When operating from a separate machine across the LAN, pass the base URL (or set `AGEDASHI_URL`):

```bash
# Provide URL and credentials
export AGEDASHI_URL="http://192.168.1.50"
export AGEDASHI_PIN="123456"       # Required for /admin/* modifications
export AGEDASHI_TOKEN="agent-secret" # Required for /events API

# Commands transparently route via HTTP
python3 skills/agedashi/scripts/agedashi.py status
python3 skills/agedashi/scripts/agedashi.py message set "Dinner at 19:30"
python3 skills/agedashi/scripts/agedashi.py events add --title "Meeting" --date 2026-11-10 --time 09:00
```

### Direct HTTP Endpoints (curl reference)

- **Read State**: `GET /admin/state` (No auth required)
- **Set Message**: `POST /admin/message` (`X-Pin: <pin>`, JSON: `{"text": "...", "expires_local": "..."}`)
- **Set Timings**: `POST /admin/timings` (`X-Pin: <pin>`, JSON: `{"timings": {...}}`)
- **Configure Solar**: `POST /admin/solar` (`X-Pin: <pin>`, JSON: `{"solar": {...}}`)
- **Add Event**: `POST /events` (`Authorization: Bearer <token>`, JSON: `{"title": "...", "date": "...", "time": "..."}`)
- **List Events**: `GET /events` (`Authorization: Bearer <token>`)
- **Delete Event**: `DELETE /events/<uid>` (`Authorization: Bearer <token>`)

See [references/admin_api.md](./references/admin_api.md) for full endpoint specifications and schemas.

---

## 4. Key Decision Logic & Business Rules

### A/C Recommendation Engine (`solis_ac.py`)
The system evaluates whether surplus solar energy justifies running domestic air conditioning:
1. **Discharging Guard**: If battery is discharging (`charge_kw < -0.05 kW`), verdict is `WAIT`.
2. **Min Charge Guard**: If battery SOC < 60% (`ac_min_soc`), verdict is `WAIT`.
3. **Hysteresis**: If previously `GO`, remains `GO` as long as battery is not discharging and SOC $\ge$ 60%.
4. **Full Battery Rule**: If battery $\ge$ 95% (`ac_full_soc`) and not discharging, verdict is `GO`.
5. **Low Solar Guard**: Panel generation must be $\ge$ 2.0 kW (`ac_min_pv_kw`) unless battery is full.
6. **Cloud Guard**: Forecast cloud cover must be $\le$ 60% (`ac_max_cloud`) unless battery is full.
7. **Primary Rule**: If battery charging power > 80% (`ac_charge_ratio`) of panel generation and SOC $\ge$ 60%, verdict is `GO`.

### Alert Precedence
1. **GDACS Tropical Cyclones**: Active storms within `storm_km` (default: 1500 km) display: `🌀 TYPHOON/HURRICANE/CYCLONE ALERT: ...`.
2. **Wind Gusts**: Forecast gusts exceeding `gust_warn` (60 km/h) or `gust_severe` (90 km/h) display: `⚠️ WIND ALERT: ...`.

### Dashboard Visual Palette
- Background: `#010228` (navy)
- Text: `#DBF5FA` (ice)
- Agent Events: `#3AB795` (palette green)
- Alerts: `#DD2D4A` (amaranth)
- Information: `#00B4D8` (cyan)
- Highlights / Sun: `#FFD60A` (yellow)

---

## 5. Reference Documentation

- [references/data_contract.md](./references/data_contract.md): Schemas for `data.json`, `message.json`, and Modbus TCP register mappings.
- [references/admin_api.md](./references/admin_api.md): Complete HTTP API reference and authentication rules.
- [references/event_schema.md](./references/event_schema.md): RFC 5545 iCalendar specification, line folding, and concurrency locking.
