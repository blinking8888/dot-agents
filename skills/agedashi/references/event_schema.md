# Agedashi Calendar Event Schema & Technical Reference

This document provides technical details on the RFC 5545 `.ics` formatting, concurrency locking, and API validation implemented in Agedashi.

---

## 1. RFC 5545 iCalendar Specification

The agent calendar (`agent.ics`) is maintained strictly according to RFC 5545 using Python's standard library.

### Calendar Structure
```text
BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//agedashi//agent//EN
CALSCALE:GREGORIAN
BEGIN:VEVENT
...
END:VEVENT
END:VCALENDAR
```
- Lines terminate with standard CRLF (`\r\n`).
- Lines exceeding 75 octets are folded according to RFC 5545 §3.1 (continuation lines start with a single space `\r\n `). Multi-byte UTF-8 sequences are protected from being split mid-character.

### Event Format: Timed Events
Timed events are converted from the local timezone specified in `config.json` (`tz`) to UTC upon storage, indicated by the `Z` suffix. Naive or floating times are prohibited.

```text
BEGIN:VEVENT
UID:550e8400-e29b-41d4-a716-446655440000@agedashi
DTSTAMP:20261107T120000Z
SUMMARY:Dentist appointment
DTSTART:20261112T143000Z
DTEND:20261112T153000Z
DESCRIPTION:Routine checkup
END:VEVENT
```

### Event Format: All-Day Events
All-day events use `VALUE=DATE` formatting:
- `DTSTART` specifies the start day (`YYYYMMDD`).
- `DTEND` specifies the day following the end day (`YYYYMMDD`), conforming to iCalendar exclusive-end conventions.

```text
BEGIN:VEVENT
UID:6ba7b810-9dad-11d1-80b4-00c04fd430c8@agedashi
DTSTAMP:20261107T120000Z
SUMMARY:Community Inset Day
DTSTART;VALUE=DATE:20261115
DTEND;VALUE=DATE:20261116
DESCRIPTION:School closed
END:VEVENT
```

### Text Escaping
Text values in `SUMMARY` and `DESCRIPTION` are escaped:
- Backslash `\` $\to$ `\\`
- Semicolon `;` $\to$ `\;`
- Comma `,` $\to$ `\,`
- Newline `\n` or `\r\n` $\to$ `\n`

---

## 2. Concurrency & Storage Integrity

To prevent file corruption and reduce SD card wear on the Raspberry Pi:

1. **Advisory Locking (`fcntl.flock`)**:
   - Every read and write acquires an exclusive lock on `agent.ics.lock`.
   - The lock file is created adjacent to `agent.ics`.
   - Context managers guarantee the lock is released even if exceptions occur.

2. **Atomic Writes**:
   - Calendar modifications are written to `agent.ics.tmp` and flushed to disk (`os.fsync`) before being renamed over `agent.ics` via `os.replace`.
   - The file is only rewritten if the event set has actually changed (avoiding needless SD card wear).

3. **Corrupt Calendar Recovery**:
   - If `agent.ics` contains invalid or malformed data that cannot be parsed into VEVENT blocks, it is automatically backed up to `agent.ics.bak` with a timestamped warning on stderr, and a clean calendar is re-initialized.

4. **Retention Pruning**:
   - Events whose end time (`DTEND`) or date ended more than `agent_retain_days` (default: 30 days) before the current time are automatically dropped.

---

## 3. HTTP API Error Codes

The `/events` endpoints in `serve.py` return consistent HTTP status codes:

| HTTP Status | Condition | Example Response |
|---|---|---|
| `200 OK` | Operation succeeded | `{"ok": true, "uid": "..."}` or `{"ok": true, "events": [...]}` |
| `400 Bad Request` | Missing required fields, invalid date/time format, negative duration | `{"ok": false, "error": "Invalid date format"}` |
| `401 Unauthorized` | Missing or invalid `Authorization: Bearer <agent_token>` header | `{"error": "Unauthorized"}` |
| `404 Not Found` | Target event UID does not exist on `DELETE` | `{"ok": false, "error": "Event not found"}` |
| `413 Payload Too Large` | Request body exceeds 4 KB | `{"error": "Request body exceeds 4 KB limit"}` |
| `500 Server Error` | Unhandled internal exception during calendar write | `{"ok": false, "error": "..."}` |
