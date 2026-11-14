#!/usr/bin/env python3
"""Agent-writable iCal feed management for Agedashi.
Maintains agent events in RFC 5545 .ics format with file locking and atomic writes.
"""
import argparse
import datetime as dt
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import uuid
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))


def find_config_path(explicit_path=None):
    if explicit_path:
        return explicit_path
    candidates = [
        os.path.join(HERE, "config.json"),
        os.path.join(os.getcwd(), "config.json"),
    ]
    p = HERE
    for _ in range(5):
        parent = os.path.dirname(p)
        if parent == p:
            break
        candidates.append(os.path.join(parent, "config.json"))
        p = parent
    for cand in candidates:
        if os.path.isfile(cand):
            return cand
    return os.path.join(HERE, "config.json")


def load_config(cfg_path=None):
    explicit = bool(cfg_path)
    resolved_path = find_config_path(cfg_path)
    cfg = {}
    if os.path.exists(resolved_path):
        try:
            with open(resolved_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            cfg["_config_path"] = resolved_path
        except Exception as e:
            sys.stderr.write(f"Warning: could not read {resolved_path}: {e}\n")
    elif explicit:
        sys.stderr.write(f"Warning: config file not found: {resolved_path}\n")
    return cfg


def escape_text(s):
    if s is None:
        return ""
    s = str(s).replace("\r\n", "\n").replace("\r", "\n")
    s = s.replace("\\", "\\\\")
    s = s.replace(";", r"\;")
    s = s.replace(",", r"\,")
    s = s.replace("\n", r"\n")
    return s


def unescape_text(s):
    if not s:
        return ""
    return re.sub(
        r'\\([nN,;\\"])',
        lambda m: "\n" if m.group(1).lower() == "n" else m.group(1),
        str(s)
    )


def fold_line(line_str, limit=75):
    """Fold a content line so no CRLF-terminated line exceeds limit octets."""
    line_bytes = line_str.encode("utf-8")
    if len(line_bytes) <= limit:
        return line_bytes

    parts = []
    current_limit = limit
    while len(line_bytes) > current_limit:
        # Find split index <= current_limit that doesn't split a multi-byte UTF-8 char
        split_idx = current_limit
        # In UTF-8, continuation bytes start with bits 10xxxxxx (0x80 to 0xBF)
        while split_idx > 0 and (line_bytes[split_idx] & 0xC0) == 0x80:
            split_idx -= 1
        if split_idx == 0:
            # Fallback if single character exceeds limit
            split_idx = current_limit
        parts.append(line_bytes[:split_idx])
        # Next line starts with space (1 octet), so payload limit is limit - 1
        line_bytes = b" " + line_bytes[split_idx:]
        current_limit = limit
    if line_bytes:
        parts.append(line_bytes)
    return b"\r\n".join(parts)


def unfold_lines(text):
    """Unfold RFC 5545 folded lines into logical lines."""
    raw_lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    logical = []
    for line in raw_lines:
        if not line:
            continue
        if (line.startswith(" ") or line.startswith("\t")) and logical:
            logical[-1] += line[1:]
        else:
            logical.append(line)
    return logical


def parse_ics(ics_content):
    """Parse raw ICS string into list of event dicts."""
    lines = unfold_lines(ics_content)
    events = []
    saw_begin = False
    saw_end = False
    in_cal = False
    in_vevent = False
    current_ev = {}

    for line in lines:
        clean = line.strip().upper()
        if clean == "BEGIN:VCALENDAR":
            saw_begin = True
            in_cal = True
            continue
        elif clean == "END:VCALENDAR":
            saw_end = True
            in_cal = False
            continue

        if line.startswith("BEGIN:VEVENT"):
            in_vevent = True
            current_ev = {}
            continue
        elif line.startswith("END:VEVENT"):
            if in_vevent and "uid" in current_ev:
                events.append(current_ev)
            in_vevent = False
            current_ev = {}
            continue

        if in_vevent:
            if ":" not in line:
                continue
            prop_part, val_part = line.split(":", 1)
            prop_sub = prop_part.split(";")
            prop_name = prop_sub[0].upper()
            params = {}
            for p in prop_sub[1:]:
                if "=" in p:
                    pk, pv = p.split("=", 1)
                    params[pk.upper()] = pv.upper()

            if prop_name == "UID":
                current_ev["uid"] = val_part.strip()
            elif prop_name == "SUMMARY":
                current_ev["summary"] = unescape_text(val_part)
            elif prop_name == "DESCRIPTION":
                current_ev["description"] = unescape_text(val_part)
            elif prop_name == "DTSTART":
                current_ev["dtstart_raw"] = val_part.strip()
                current_ev["dtstart_params"] = params
            elif prop_name == "DTEND":
                current_ev["dtend_raw"] = val_part.strip()
                current_ev["dtend_params"] = params

    if lines and (not saw_begin or not saw_end or in_cal):
        raise ValueError("Invalid VCALENDAR format: missing or unclosed VCALENDAR")
    return events


def generate_ics(events):
    """Generate RFC 5545 VCALENDAR bytes from event dicts."""
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Agedashi//Agent Calendar//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
    ]
    now_utc_str = dt.datetime.now(ZoneInfo("UTC")).strftime("%Y%m%dT%H%M%SZ")

    for ev in events:
        lines.append("BEGIN:VEVENT")
        lines.append(f"UID:{ev['uid']}")
        lines.append(f"DTSTAMP:{now_utc_str}")
        lines.append(f"SUMMARY:{escape_text(ev.get('summary', ''))}")
        if ev.get("description"):
            lines.append(f"DESCRIPTION:{escape_text(ev['description'])}")

        if ev.get("is_all_day"):
            lines.append(f"DTSTART;VALUE=DATE:{ev['start_date']}")
            if ev.get("end_date"):
                lines.append(f"DTEND;VALUE=DATE:{ev['end_date']}")
        else:
            lines.append(f"DTSTART:{ev['dtstart_utc']}")
            if ev.get("dtend_utc"):
                lines.append(f"DTEND:{ev['dtend_utc']}")

        lines.append("END:VEVENT")

    lines.append("END:VCALENDAR")

    folded_lines = [fold_line(line) for line in lines]
    return b"\r\n".join(folded_lines) + b"\r\n"


def _read_events_locked(ics_path):
    if not os.path.exists(ics_path):
        return []
    with open(ics_path, "r", encoding="utf-8", errors="replace") as f:
        content = f.read()
    if not content.strip():
        return []
    try:
        raw_events = parse_ics(content)
    except Exception as e:
        sys.stderr.write(f"Warning: corrupt ICS file {ics_path}: {e}. Backing up to {ics_path}.bak\n")
        try:
            shutil.copy2(ics_path, ics_path + ".bak")
        except Exception as copy_err:
            sys.stderr.write(f"Error creating backup: {copy_err}\n")
        return []

    parsed = []
    for r in raw_events:
        dtstart_raw = r.get("dtstart_raw", "")
        dtstart_params = r.get("dtstart_params", {})
        dtend_raw = r.get("dtend_raw", "")

        is_all_day = dtstart_params.get("VALUE") == "DATE" or (len(dtstart_raw) == 8 and "T" not in dtstart_raw)
        if is_all_day:
            s_date = dtstart_raw[:8]
            if dtend_raw:
                e_date = dtend_raw[:8]
            else:
                try:
                    d_parsed = dt.date(int(s_date[:4]), int(s_date[4:6]), int(s_date[6:8]))
                    e_date = (d_parsed + dt.timedelta(days=1)).strftime("%Y%m%d")
                except Exception:
                    e_date = s_date
            parsed.append({
                "uid": r["uid"],
                "summary": r.get("summary", ""),
                "description": r.get("description", ""),
                "is_all_day": True,
                "start_date": s_date,
                "end_date": e_date,
            })
        else:
            parsed.append({
                "uid": r["uid"],
                "summary": r.get("summary", ""),
                "description": r.get("description", ""),
                "is_all_day": False,
                "dtstart_utc": dtstart_raw,
                "dtend_utc": dtend_raw,
            })
    return parsed


def _write_events_locked(ics_path, events):
    """Write events to ics_path atomically with fsync for SD card integrity."""
    ics_bytes = generate_ics(events)
    tmp_path = ics_path + ".tmp"
    with open(tmp_path, "wb") as f:
        f.write(ics_bytes)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp_path, ics_path)


def _prune_event_list(events, retain_days):
    if retain_days is None or retain_days < 0:
        return events, 0
    cutoff_utc = dt.datetime.now(ZoneInfo("UTC")) - dt.timedelta(days=retain_days)
    kept = []
    pruned_count = 0
    for ev in events:
        if ev.get("is_all_day"):
            end_d_str = ev.get("end_date") or ev.get("start_date")
            try:
                d = dt.date(int(end_d_str[:4]), int(end_d_str[4:6]), int(end_d_str[6:8]))
                ev_end_dt = dt.datetime.combine(d, dt.time.max, tzinfo=ZoneInfo("UTC"))
            except Exception:
                ev_end_dt = cutoff_utc
        else:
            end_s = ev.get("dtend_utc") or ev.get("dtstart_utc")
            try:
                clean_s = end_s.replace("Z", "")
                ev_end_dt = dt.datetime.strptime(clean_s, "%Y%m%dT%H%M%S").replace(tzinfo=ZoneInfo("UTC"))
            except Exception:
                ev_end_dt = cutoff_utc

        if ev_end_dt < cutoff_utc:
            pruned_count += 1
        else:
            kept.append(ev)
    return kept, pruned_count


class LockFile:
    def __init__(self, lock_path):
        self.lock_path = lock_path
        self.fd = None

    def __enter__(self):
        os.makedirs(os.path.dirname(os.path.abspath(self.lock_path)), exist_ok=True)
        self.fd = open(self.lock_path, "w+")
        fcntl.flock(self.fd, fcntl.LOCK_EX)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.fd:
            try:
                fcntl.flock(self.fd, fcntl.LOCK_UN)
            except Exception:
                pass
            try:
                self.fd.close()
            except Exception:
                pass


def add_event(
    ics_path,
    title,
    date_str,
    time_str=None,
    duration=None,
    note=None,
    tz_name="Europe/London",
    retain_days=30,
):
    lock_path = ics_path + ".lock"
    with LockFile(lock_path):
        events = _read_events_locked(ics_path)
        events, _ = _prune_event_list(events, retain_days)

        uid = f"{uuid.uuid4()}@agedashi"
        is_all_day = not time_str

        if is_all_day:
            start_d = dt.date.fromisoformat(date_str)
            dur_days = 1
            if duration and int(duration) > 0:
                dur_days = max(1, (int(duration) + 1439) // 1440)
            end_d = start_d + dt.timedelta(days=dur_days)

            new_ev = {
                "uid": uid,
                "summary": str(title),
                "description": note or "",
                "is_all_day": True,
                "start_date": start_d.strftime("%Y%m%d"),
                "end_date": end_d.strftime("%Y%m%d"),
            }
        else:
            tz = ZoneInfo(tz_name)
            d_obj = dt.date.fromisoformat(date_str)
            t_obj = dt.time.fromisoformat(time_str)
            local_dt = dt.datetime.combine(d_obj, t_obj, tzinfo=tz)
            start_utc = local_dt.astimezone(ZoneInfo("UTC"))

            dur_mins = int(duration) if duration else 60
            end_utc = start_utc + dt.timedelta(minutes=dur_mins)

            new_ev = {
                "uid": uid,
                "summary": str(title),
                "description": note or "",
                "is_all_day": False,
                "dtstart_utc": start_utc.strftime("%Y%m%dT%H%M%SZ"),
                "dtend_utc": end_utc.strftime("%Y%m%dT%H%M%SZ"),
            }

        events.append(new_ev)
        _write_events_locked(ics_path, events)

        return {"ok": True, "uid": uid}


def list_events(ics_path, tz_name="Europe/London"):
    lock_path = ics_path + ".lock"
    with LockFile(lock_path):
        events = _read_events_locked(ics_path)

    tz = ZoneInfo(tz_name)
    out_events = []

    for ev in events:
        uid = ev["uid"]
        title = ev.get("summary", "")
        note = ev.get("description", "")
        if ev.get("is_all_day"):
            s_raw = ev.get("start_date", "")
            e_raw = ev.get("end_date", "")
            date_fmt = f"{s_raw[:4]}-{s_raw[4:6]}-{s_raw[6:8]}"
            dur = 1440
            if len(s_raw) == 8 and len(e_raw) == 8:
                try:
                    d1 = dt.date(int(s_raw[:4]), int(s_raw[4:6]), int(s_raw[6:8]))
                    d2 = dt.date(int(e_raw[:4]), int(e_raw[4:6]), int(e_raw[6:8]))
                    dur = max(1440, (d2 - d1).days * 1440)
                except Exception:
                    pass
            out_events.append({
                "uid": uid,
                "title": title,
                "date": date_fmt,
                "time": "",
                "duration": dur,
                "note": note,
            })
        else:
            s_raw = ev.get("dtstart_utc", "").replace("Z", "")
            e_raw = ev.get("dtend_utc", "").replace("Z", "")
            try:
                s_utc = dt.datetime.strptime(s_raw, "%Y%m%dT%H%M%S").replace(tzinfo=ZoneInfo("UTC"))
                s_local = s_utc.astimezone(tz)
                date_fmt = s_local.strftime("%Y-%m-%d")
                time_fmt = s_local.strftime("%H:%M")
                dur = 60
                if e_raw:
                    e_utc = dt.datetime.strptime(e_raw, "%Y%m%dT%H%M%S").replace(tzinfo=ZoneInfo("UTC"))
                    dur = int((e_utc - s_utc).total_seconds() // 60)
            except Exception:
                date_fmt = ""
                time_fmt = ""
                dur = 0

            out_events.append({
                "uid": uid,
                "title": title,
                "date": date_fmt,
                "time": time_fmt,
                "duration": dur,
                "note": note,
            })

    # Sort events chronologically: date, time, title
    out_events.sort(key=lambda x: (x["date"], x["time"], x["title"]))
    return {"ok": True, "events": out_events}


def delete_event(ics_path, uid):
    lock_path = ics_path + ".lock"
    with LockFile(lock_path):
        events = _read_events_locked(ics_path)
        matching = [e for e in events if e.get("uid") == uid]
        if not matching:
            return {"ok": False, "error": "Event not found"}

        remaining = [e for e in events if e.get("uid") != uid]
        _write_events_locked(ics_path, remaining)

        return {"ok": True, "deleted": uid}


def prune_events(ics_path, retain_days=30):
    lock_path = ics_path + ".lock"
    with LockFile(lock_path):
        events = _read_events_locked(ics_path)
        kept, pruned_count = _prune_event_list(events, retain_days)
        if pruned_count > 0:
            _write_events_locked(ics_path, kept)

        return {"ok": True, "pruned": pruned_count}


def trigger_fetch(cfg_dir=None):
    candidates = []
    if cfg_dir:
        candidates.append(os.path.join(cfg_dir, "fetch.py"))
    candidates.extend([
        os.path.join(HERE, "fetch.py"),
        os.path.join(os.getcwd(), "fetch.py"),
    ])
    p = HERE
    for _ in range(5):
        parent = os.path.dirname(p)
        if parent == p:
            break
        candidates.append(os.path.join(parent, "fetch.py"))
        p = parent
    for cand in candidates:
        if os.path.isfile(cand):
            try:
                res = subprocess.run([sys.executable, cand], cwd=os.path.dirname(cand), timeout=30, capture_output=True, text=True)
                if res.returncode != 0:
                    sys.stderr.write(f"Warning: fetch.py failed (exit {res.returncode}): {res.stderr.strip()}\n")
                return
            except Exception as e:
                sys.stderr.write(f"Warning: fetch trigger failed: {e}\n")
                return


def build_parser():
    parser = argparse.ArgumentParser(description="Agedashi Agent Calendar Manager")
    parser.add_argument("--config", help="Path to config.json")
    parser.add_argument("--ics", help="Path to agent.ics")
    parser.add_argument("--tz", help="Timezone name")
    parser.add_argument("--retain-days", type=int, help="Retention period in days")
    parser.add_argument("--no-fetch", action="store_true", help="Do not trigger fetch.py")

    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    # add
    p_add = subparsers.add_parser("add", help="Add calendar event")
    p_add.add_argument("--title", required=True, help="Event title")
    p_add.add_argument("--date", required=True, help="Event date (YYYY-MM-DD)")
    p_add.add_argument("--time", help="Event start time (HH:MM)")
    p_add.add_argument("--duration", type=int, help="Event duration in minutes")
    p_add.add_argument("--note", help="Event description/note")
    p_add.add_argument("--no-fetch", action="store_true", default=argparse.SUPPRESS, help="Do not trigger fetch.py")

    # list
    subparsers.add_parser("list", help="List calendar events")

    # delete
    p_del = subparsers.add_parser("delete", help="Delete calendar event")
    p_del.add_argument("--uid", required=True, help="UID of event to delete")
    p_del.add_argument("--no-fetch", action="store_true", default=argparse.SUPPRESS, help="Do not trigger fetch.py")

    # prune
    p_prune = subparsers.add_parser("prune", help="Prune old events")
    p_prune.add_argument("--no-fetch", action="store_true", default=argparse.SUPPRESS, help="Do not trigger fetch.py")

    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)

    cfg = load_config(args.config)
    cfg_file = cfg.get("_config_path")
    cfg_dir = os.path.dirname(os.path.abspath(cfg_file)) if cfg_file else HERE

    if not args.ics:
        ics_path = cfg.get("agent_ics")
        web_root = cfg.get("web_root")
        if web_root and not os.path.exists(web_root):
            web_root = ""
        if not web_root:
            out_path = cfg.get("out")
            web_root = os.path.dirname(os.path.abspath(out_path)) if out_path else cfg_dir
        elif not os.path.isabs(web_root):
            web_root = os.path.normpath(os.path.join(cfg_dir, web_root))
        if not ics_path:
            ics_path = os.path.join(web_root, "agent.ics")
        elif not os.path.isabs(ics_path):
            ics_path = os.path.normpath(os.path.join(web_root, ics_path))
    else:
        ics_path = args.ics
    tz_name = args.tz or cfg.get("tz") or "Europe/London"
    retain_days = args.retain_days if args.retain_days is not None else cfg.get("agent_retain_days", 30)
    no_fetch = getattr(args, "no_fetch", False)

    try:
        ZoneInfo(tz_name)
    except Exception:
        sys.stderr.write(f"Error: Invalid timezone: {tz_name}\n")
        print(json.dumps({"ok": False, "error": f"Invalid timezone: {tz_name}"}))
        sys.exit(1)

    should_fetch = False

    if args.subcommand == "add":
        if not args.title or not args.title.strip():
            sys.stderr.write("Error: Title cannot be empty\n")
            print(json.dumps({"ok": False, "error": "Title cannot be empty"}))
            sys.exit(1)

        try:
            dt.date.fromisoformat(args.date)
        except Exception:
            sys.stderr.write(f"Error: Invalid date format: {args.date}\n")
            print(json.dumps({"ok": False, "error": f"Invalid date: {args.date}"}))
            sys.exit(1)

        if args.time:
            try:
                dt.time.fromisoformat(args.time)
            except Exception:
                sys.stderr.write(f"Error: Invalid time format: {args.time}\n")
                print(json.dumps({"ok": False, "error": f"Invalid time: {args.time}"}))
                sys.exit(1)

        if args.duration is not None and args.duration <= 0:
            sys.stderr.write(f"Error: Duration must be positive: {args.duration}\n")
            print(json.dumps({"ok": False, "error": f"Duration must be positive: {args.duration}"}))
            sys.exit(1)

        res = add_event(
            ics_path=ics_path,
            title=args.title,
            date_str=args.date,
            time_str=args.time,
            duration=args.duration,
            note=args.note,
            tz_name=tz_name,
            retain_days=retain_days,
        )
        should_fetch = res.get("ok", False)

    elif args.subcommand == "list":
        res = list_events(ics_path=ics_path, tz_name=tz_name)

    elif args.subcommand == "delete":
        res = delete_event(ics_path=ics_path, uid=args.uid)
        should_fetch = res.get("ok", False)

    elif args.subcommand == "prune":
        res = prune_events(ics_path=ics_path, retain_days=retain_days)
        should_fetch = res.get("ok", False) and res.get("pruned", 0) > 0

    ok = res.get("ok", False)
    if ok and should_fetch and not no_fetch:
        trigger_fetch(cfg_dir)

    print(json.dumps(res))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
