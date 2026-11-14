# Agedashi Admin & Agent HTTP API Reference

The Agedashi backend (`serve.py`) runs bound to `127.0.0.1:8081` on the Raspberry Pi. Nginx proxies requests on port 80 to this service with LAN CIDR subnet restrictions.

---

## 1. Authentication & Security Model

Agedashi implements two separate authentication mechanisms:

1. **Admin Endpoints (`/admin/*`)**:
   - Requires header: `X-Pin: <6-digit PIN>`
   - Authenticated using constant-time comparison (`hmac.compare_digest`).
   - Guarded by `LockoutTracker`: 3 consecutive incorrect PIN attempts trigger a rate-limiting lockout with progressive backoff (60 s $\to$ 300 s $\to$ 900 s $\to$ 1800 s). Returns `429 Too Many Requests` with a `Retry-After` header.

2. **Agent Calendar Endpoints (`/events`)**:
   - Requires header: `Authorization: Bearer <agent_token>`
   - Authenticated using constant-time comparison (`hmac.compare_digest`).
   - Rejecting with `401 Unauthorized` if token is missing or incorrect.
   - Body size capped at 4 KB (`413 Payload Too Large` if exceeded).

---

## 2. Admin Endpoints (`/admin/*`)

### `GET /admin/state`
Returns read-only snapshot of current banner message, uploaded photo list, display screen durations, and inverter settings.

- **Auth**: None required for read-only state.
- **Response**: `200 OK`
  ```json
  {
    "text": "Bins out tonight",
    "expires": "2026-11-07T18:00:00Z",
    "photos": ["1793588137000.jpg"],
    "timings": {
      "dash": 300,
      "date": 15,
      "calendar": 15,
      "weather": 15,
      "events": 15,
      "battery": 15,
      "message": 15,
      "photo": 15
    },
    "solar": {
      "solis_ip": "192.168.0.158",
      "solis_unit": 1,
      "ac_min_soc": 60,
      "ac_charge_ratio": 0.80,
      "ac_min_pv_kw": 2.0,
      "ac_full_soc": 95,
      "ac_headroom_kw": 1.0,
      "ac_max_cloud": 60
    }
  }
  ```

---

### `POST /admin/message`
Updates or clears the top banner announcement.

- **Auth**: `X-Pin: <pin>`
- **Request Body (JSON)**:
  ```json
  {
    "text": "Plumber arriving at 14:00",
    "expires_local": "2026-11-07T14:00"
  }
  ```
  *(To clear the message, pass `{"text": ""}`)*
- **Response**: `200 OK` `{"text": "...", "expires": "...", "photos": [...], "timings": {...}}`

---

### `POST /admin/timings`
Saves default screen display durations in seconds across all dashboard clients.

- **Auth**: `X-Pin: <pin>`
- **Request Body (JSON)**:
  ```json
  {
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
- **Validation**: All durations must be integers `0`–`86400`. At least one duration must be $> 0$.
- **Response**: `200 OK`

---

### `POST /admin/solar`
Updates Solis inverter IP and A/C recommendation thresholds in `config.json` and triggers an immediate background `fetch.py` run.

- **Auth**: `X-Pin: <pin>`
- **Request Body (JSON)**:
  ```json
  {
    "solar": {
      "solis_ip": "192.168.0.158",
      "solis_unit": 1,
      "ac_min_soc": 60,
      "ac_charge_ratio": 0.80,
      "ac_min_pv_kw": 2.0,
      "ac_full_soc": 95,
      "ac_headroom_kw": 1.0,
      "ac_max_cloud": 60
    }
  }
  ```
- **Response**: `200 OK` `{"solar": {...}, "ok": true}`

---

### `POST /admin/photo`
Uploads a JPEG slideshow image (max 1 MB, recommended 16:9 aspect ratio, max 30 photos total).

- **Auth**: `X-Pin: <pin>`
- **Headers**: `Content-Type: image/jpeg`
- **Body**: Raw JPEG bytes (validated for JPEG magic bytes `\xff\xd8\xff`).
- **Response**: `200 OK`

---

### `POST /admin/delete`
Deletes a photo from the slideshow list.

- **Auth**: `X-Pin: <pin>`
- **Request Body (JSON)**: `{"name": "1793588137000.jpg"}`
- **Response**: `200 OK`

---

## 3. Agent Calendar Endpoints (`/events`)

Programmatic calendar management endpoints. Changes automatically trigger a background sync with `fetch.py`.

### `GET /events`
Returns all scheduled agent events sorted chronologically in the configured local timezone.

- **Auth**: `Authorization: Bearer <agent_token>`
- **Response**: `200 OK`
  ```json
  {
    "ok": true,
    "events": [
      {
        "uid": "550e8400-e29b-41d4-a716-446655440000@agedashi",
        "title": "Dentist appointment",
        "date": "2026-11-12",
        "time": "14:30",
        "duration": 60,
        "note": "Routine checkup"
      }
    ]
  }
  ```

---

### `POST /events`
Adds a new calendar event to `agent.ics` and automatically runs retention pruning.

- **Auth**: `Authorization: Bearer <agent_token>`
- **Request Body (JSON, max 4 KB)**:
  ```json
  {
    "title": "Community Inset Day",
    "date": "2026-11-15",
    "time": "14:30",
    "duration": 60,
    "note": "School closed"
  }
  ```
  *(Omit `"time"` for an all-day event; omit `"duration"` to default to 60 minutes for timed events)*
- **Response**: `200 OK` `{"ok": true, "uid": "<new_uid>@agedashi"}`

---

### `DELETE /events/<uid>`
Removes an event by its UID.

- **Auth**: `Authorization: Bearer <agent_token>`
- **URL**: `DELETE /events/<uid>` (URL-encode `@` as `%40` if needed)
- **Response**:
  - `200 OK` `{"ok": true, "deleted": "<uid>"}`
  - `404 Not Found` `{"ok": false, "error": "Event not found"}`
