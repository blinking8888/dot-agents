# Agedashi Data Contract & Technical Reference

This document defines the data structures, JSON schemas, Modbus TCP register mapping, and decision algorithms used by Agedashi.

---

## 1. `data.json` Schema (Written by `fetch.py`)

`fetch.py` is invoked periodically by cron (every 10 minutes) or immediately upon event/message changes. It aggregates data from Open-Meteo, GDACS, Solis Inverter Modbus TCP, and iCal feeds, writing `data.json` atomically via `.tmp` file and `os.replace`.

```json
{
  "updated": "2026-11-07T12:00:00Z",
  "weather": {
    "temp": 14.2,
    "code": 3,
    "cloud": 75,
    "is_day": 1,
    "days": [
      {
        "date": "2026-11-07",
        "code": 3,
        "tmax": 16.0,
        "tmin": 9.0,
        "cloud": 75,
        "sun_kwh_m2": 2.1,
        "gust": 25,
        "rain": 0.0
      }
    ]
  },
  "solar": {
    "soc": 72,
    "pv": 3.8,
    "pv_unit": "kW",
    "today": 14.2,
    "today_unit": "kWh",
    "load_kw": 0.6,
    "charge_kw": 3.2,
    "refreshing": false
  },
  "aircon": {
    "state": "go",
    "reason": "Charging 3.2 kW (>80% of solar) at 72%",
    "refreshing": false
  },
  "window": {
    "from": "2026-09-01",
    "to": "2027-01-31"
  },
  "events": [
    {
      "date": "2026-11-12",
      "time": "14:30",
      "title": "Dentist appointment",
      "color": "#3AB795"
    }
  ],
  "advice": "",
  "storms": []
}
```

### Key Field Descriptions
- `weather.is_day`: `1` for daytime, `0` for nighttime (from Open-Meteo).
- `weather.days`: 3 forecast days containing `tmax`, `tmin`, `sun_kwh_m2` (solar irradiance), `gust` (max wind gust km/h), and `rain` (precipitation sum mm).
- `solar`: Empty object `{}` when inverter is not configured. When inverter temporarily fails to respond, last-known metrics are preserved with `"refreshing": true`.
- `aircon.state`: Either `"go"` or `"wait"`.
- `advice`: Combined advisory message (storm warning followed by wind warning) displayed in the top banner when active; empty string `""` otherwise.
- `window`: Bounding dates for fetched calendar events (1st of month -2 through last day of month +2).
- `events`: List of events sorted by `date` and `time` (cap: 800 events). May include `"is_holiday": true`.

---

## 2. `message.json` Schema (Written by `serve.py`)

`message.json` stores the user-editable banner announcement, active photo list, and screen display durations.

```json
{
  "text": "Bins out tonight",
  "expires": "2026-11-07T18:00:00Z",
  "photos": [
    "1793588137000.jpg"
  ],
  "timings": {
    "dash": 300,
    "date": 15,
    "calendar": 15,
    "weather": 15,
    "events": 15,
    "battery": 15,
    "message": 15,
    "photo": 15
  }
}
```

- `text`: Max 200 characters. Sanitized using `esc()` on client side.
- `expires`: ISO-8601 UTC timestamp after which the banner is automatically treated as expired and cleared from the UI.
- `photos`: Array of JPEG filenames in `photos/` (max 30).
- `timings`: Durations in seconds (`0` skips that screen in screensaver rotation; setting `dash: 0` puts the tablet in continuous screensaver mode where tapping wakes Home for 60 s).

---

## 3. Solis Inverter Modbus TCP Register Map

Agedashi reads registers directly from the Solis Wi-Fi stick (S2-WL-ST) over local Wi-Fi on port 502 using pure Python stdlib (`socket` + `struct`). Strictly read-only (Function Code 4: Read Input Registers).

| Register Address | Name | Type / Scale | Unit | Description |
|---|---|---|---|---|
| `33139` | Battery SOC | `U16` | `%` | State of charge (0–100%) |
| `33057`–`33058` | PV Power | `U32` (big-endian) | `W` | Real-time panel generation power |
| `33035` | Energy Today | `U16` $\times 0.1$ | `kWh` | Total energy generated today |
| `33148` | House Load | `U16` | `W` | Total household power consumption |
| `33149`–`33150` | Battery Flow | `U32` (big-endian) | `W` | Battery charge or discharge magnitude |
| `33135` | Battery Direction | `U16` | Flag | `1` = discharging, `0` = charging / idle |

---

## 4. `config.json` Settings Reference

| Key | Default | Type | Description |
|---|---|---|---|
| `lat`, `lon` | `0.0`, `0.0` | Float | Coordinates for weather, sunrise/sunset, and storm tracking |
| `tz` | `"Europe/London"` | String | IANA timezone name |
| `solis_ip` | `""` | String | LAN IP or hostname of Solis Wi-Fi stick (empty disables solar) |
| `solis_unit` | `1` | Integer | Modbus slave unit ID (1–255) |
| `ac_min_soc` | `60` | Integer | Minimum battery SOC (%) required before A/C recommendation |
| `ac_charge_ratio` | `0.80` | Float | Battery charge fraction of solar generation required (0.0–1.0) |
| `ac_min_pv_kw` | `2.0` | Float | Minimum solar generation required (kW) |
| `ac_full_soc` | `95` | Integer | SOC considered full (triggers A/C when holding charge) |
| `ac_headroom_kw` | `1.0` | Float | Spare solar power needed when battery is full (kW) |
| `ac_max_cloud` | `60` | Integer | Maximum forecast cloud cover allowable (%) |
| `ical_urls` | `[]` | List | Calendar sources: `{"url": "...", "color": "#...", "is_holiday": bool}` |
| `agent_ics` | `"./agent.ics"` | String | Path to agent calendar feed RFC 5545 file |
| `agent_token` | `""` | String | Secret Bearer token for agent calendar HTTP API |
| `agent_retain_days` | `30` | Integer | Retention window in days for agent events |
| `message_pin` | `""` | String | 6-digit PIN for Admin modifications |
| `storm_km` | `1500` | Integer | Alert radius in km for active GDACS tropical cyclones |
| `gust_warn` | `60` | Integer | Forecast wind gust threshold for strong wind warning (km/h) |
| `gust_severe` | `90` | Integer | Forecast wind gust threshold for damaging wind warning (km/h) |
| `out` | `"./data.json"` | String | Output path for generated `data.json` |
