#!/usr/bin/env python3
"""Agedashi Dashboard Unified Companion CLI & Helper.

Provides unified reading and writing capabilities for the Agedashi home dashboard:
  - Telemetry: weather forecast, solar metrics, battery SOC, house load, A/C recommendation, storms.
  - Controls: calendar events, banner announcement, display timings, solar settings, manual refresh.

Supports two operational modes:
  1. Local Mode (default on Raspberry Pi or local dev environment):
     Directly reads/writes data.json, message.json, config.json, agent.ics, and executes fetch.py.
  2. Remote HTTP Mode (when --url or AGEDASHI_URL is supplied):
     Calls Agedashi's nginx/serve.py endpoints (/admin/state, /admin/message, /events, etc.)
     using --token (or AGEDASHI_TOKEN) and --pin (or AGEDASHI_PIN).
"""

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))

WMO_CODES = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    56: "Light freezing drizzle",
    57: "Dense freezing drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    66: "Light freezing rain",
    67: "Heavy freezing rain",
    71: "Slight snow",
    73: "Moderate snow",
    75: "Heavy snow",
    77: "Snow grains",
    80: "Slight rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    85: "Slight snow showers",
    86: "Heavy snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm with slight hail",
    99: "Thunderstorm with heavy hail",
}


DEFAULT_TIMINGS = {
    "dash": 300,
    "date": 15,
    "calendar": 15,
    "weather": 15,
    "events": 15,
    "battery": 15,
    "message": 15,
    "photo": 15,
}


def find_file(filename, start_dir=HERE):
    """Search for filename starting from start_dir, cwd, and up directory hierarchy."""
    candidates = [
        os.path.join(start_dir, filename),
        os.path.join(os.getcwd(), filename),
    ]
    p = start_dir
    for _ in range(5):
        parent = os.path.dirname(p)
        if parent == p:
            break
        candidates.append(os.path.join(parent, filename))
        p = parent
    for cand in candidates:
        if os.path.exists(cand):
            return cand
    return None


class AgedashiClient:
    def __init__(self, url=None, token=None, pin=None, config_path=None):
        self.url = (url or os.environ.get("AGEDASHI_URL") or "").rstrip("/")
        self.token = token or os.environ.get("AGEDASHI_TOKEN") or ""
        self.pin = pin or os.environ.get("AGEDASHI_PIN") or ""

        self.config_path = config_path or find_file("config.json")
        self.config = {}
        if self.config_path and os.path.exists(self.config_path):
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    self.config = json.load(f)
            except Exception:
                pass

        if not self.token:
            self.token = str(self.config.get("agent_token") or "")
        if not self.pin:
            self.pin = str(self.config.get("message_pin") or "")

        # Determine file locations for Local Mode
        cfg_dir = os.path.dirname(os.path.abspath(self.config_path)) if self.config_path else HERE
        web_root = self.config.get("web_root")
        if web_root and not os.path.exists(web_root):
            web_root = ""
        if not web_root:
            out_path = self.config.get("out")
            web_root = os.path.dirname(os.path.abspath(out_path)) if out_path else cfg_dir
        elif not os.path.isabs(web_root):
            web_root = os.path.normpath(os.path.join(cfg_dir, web_root))

        self.web_root = web_root
        self.data_json_path = (
            self.config.get("out")
            if (self.config.get("out") and os.path.isabs(self.config.get("out")))
            else find_file("data.json") or os.path.join(web_root, "data.json")
        )
        self.message_json_path = find_file("message.json") or os.path.join(web_root, "message.json")
        self.fetch_py_path = find_file("fetch.py")
        self.add_event_py_path = find_file("add_event.py") or os.path.join(HERE, "add_event.py")

    @property
    def is_remote(self):
        return bool(self.url)

    # -------------------------------------------------------------------------
    # HTTP Helpers
    # -------------------------------------------------------------------------
    def _http_req(self, path, method="GET", data=None, headers=None):
        target_url = f"{self.url}{path}"
        hdrs = {"Accept": "application/json"}
        if headers:
            hdrs.update(headers)

        body_bytes = None
        if data is not None:
            if isinstance(data, (dict, list)):
                body_bytes = json.dumps(data).encode("utf-8")
                hdrs["Content-Type"] = "application/json"
            elif isinstance(data, (bytes, bytearray)):
                body_bytes = bytes(data)
            elif isinstance(data, str):
                body_bytes = data.encode("utf-8")

        req = urllib.request.Request(target_url, data=body_bytes, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                resp_bytes = resp.read()
                if not resp_bytes:
                    return {}
                try:
                    return json.loads(resp_bytes.decode("utf-8"))
                except Exception:
                    return {"raw": resp_bytes.decode("utf-8", errors="replace")}
        except urllib.error.HTTPError as err:
            err_body = err.read().decode("utf-8", errors="replace")
            try:
                err_json = json.loads(err_body)
                err_msg = err_json.get("error") or err_json
            except Exception:
                err_msg = err_body.strip() or f"HTTP {err.code}: {err.reason}"
            return {"ok": False, "error": err_msg, "status": err.code}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # -------------------------------------------------------------------------
    # Status / Telemetry
    # -------------------------------------------------------------------------
    def get_data(self):
        """Read data.json telemetry."""
        if self.is_remote:
            res = self._http_req("/data.json")
            if isinstance(res, dict) and "weather" in res:
                return res
            # Fallback to /admin/state if data.json is not served directly
            state = self._http_req("/admin/state")
            return state
        if os.path.exists(self.data_json_path):
            try:
                with open(self.data_json_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                return {"error": f"Failed to read data.json: {e}"}
        return {"error": f"data.json not found at {self.data_json_path}"}

    def get_message(self):
        """Read message.json state."""
        if self.is_remote:
            return self._http_req("/admin/state")
        if os.path.exists(self.message_json_path):
            try:
                with open(self.message_json_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                return {"error": f"Failed to read message.json: {e}"}
        return {"text": "", "expires": None, "photos": [], "timings": {}}

    # -------------------------------------------------------------------------
    # Banner Message Control
    # -------------------------------------------------------------------------
    def set_message(self, text, expires_local=None):
        """Update banner message."""
        text = str(text or "").strip()
        if len(text) > 200:
            return {"ok": False, "error": "Message text exceeds 200 characters"}

        if self.is_remote:
            if not self.pin:
                return {"ok": False, "error": "Admin PIN required (pass --pin or set AGEDASHI_PIN)"}
            return self._http_req(
                "/admin/message",
                method="POST",
                headers={"X-Pin": self.pin},
                data={"text": text, "expires_local": expires_local},
            )

        # Local write
        expires_utc = None
        if text and expires_local:
            tz_name = self.config.get("tz") or "Europe/London"
            try:
                tz = ZoneInfo(tz_name)
                dt_local = dt.datetime.fromisoformat(expires_local)
                if dt_local.tzinfo is None:
                    dt_local = dt_local.replace(tzinfo=tz)
                dt_utc = dt_local.astimezone(dt.timezone.utc)
                if dt_utc <= dt.datetime.now(dt.timezone.utc):
                    return {"ok": False, "error": "Expiry must be in the future"}
                expires_utc = dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
            except Exception as e:
                return {"ok": False, "error": f"Invalid expiry date/time: {e}"}

        curr = self.get_message()
        if isinstance(curr, dict) and "error" in curr:
            curr = {}

        photos = curr.get("photos", [])
        timings = curr.get("timings", {})
        data = {"text": text, "expires": expires_utc, "photos": photos, "timings": timings}

        try:
            tmp = self.message_json_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            os.replace(tmp, self.message_json_path)
            return {"ok": True, "message": data}
        except Exception as e:
            return {"ok": False, "error": f"Failed to write message.json: {e}"}

    def clear_message(self):
        """Clear the banner announcement."""
        return self.set_message("")

    # -------------------------------------------------------------------------
    # Calendar Events Control
    # -------------------------------------------------------------------------
    def list_events(self):
        """List upcoming events."""
        if self.is_remote:
            if not self.token:
                return {"ok": False, "error": "Agent token required for /events (pass --token or set AGEDASHI_TOKEN)"}
            return self._http_req("/events", headers={"Authorization": f"Bearer {self.token}"})

        # Local mode: call add_event.py
        if os.path.exists(self.add_event_py_path):
            res = subprocess.run(
                [sys.executable, self.add_event_py_path, "list"],
                capture_output=True,
                text=True,
            )
            try:
                return json.loads(res.stdout)
            except Exception:
                return {"ok": False, "error": res.stderr.strip() or res.stdout.strip()}
        return {"ok": False, "error": "add_event.py not found"}

    def add_event(self, title, date_str, time_str=None, duration=None, note=None):
        """Add calendar event."""
        if self.is_remote:
            if not self.token:
                return {"ok": False, "error": "Agent token required for /events (pass --token or set AGEDASHI_TOKEN)"}
            payload = {"title": title, "date": date_str}
            if time_str:
                payload["time"] = time_str
            if duration:
                payload["duration"] = int(duration)
            if note:
                payload["note"] = note
            return self._http_req(
                "/events",
                method="POST",
                headers={"Authorization": f"Bearer {self.token}"},
                data=payload,
            )

        if os.path.exists(self.add_event_py_path):
            cmd = [sys.executable, self.add_event_py_path, "add", "--title", title, "--date", date_str]
            if time_str:
                cmd += ["--time", time_str]
            if duration:
                cmd += ["--duration", str(duration)]
            if note:
                cmd += ["--note", note]
            res = subprocess.run(cmd, capture_output=True, text=True)
            try:
                return json.loads(res.stdout)
            except Exception:
                return {"ok": False, "error": res.stderr.strip() or res.stdout.strip()}
        return {"ok": False, "error": "add_event.py not found"}

    def delete_event(self, uid):
        """Delete calendar event."""
        if self.is_remote:
            if not self.token:
                return {"ok": False, "error": "Agent token required for /events (pass --token or set AGEDASHI_TOKEN)"}
            enc_uid = urllib.parse.quote(uid, safe="")
            return self._http_req(
                f"/events/{enc_uid}",
                method="DELETE",
                headers={"Authorization": f"Bearer {self.token}"},
            )

        if os.path.exists(self.add_event_py_path):
            cmd = [sys.executable, self.add_event_py_path, "delete", "--uid", uid]
            res = subprocess.run(cmd, capture_output=True, text=True)
            try:
                return json.loads(res.stdout)
            except Exception:
                return {"ok": False, "error": res.stderr.strip() or res.stdout.strip()}
        return {"ok": False, "error": "add_event.py not found"}

    def prune_events(self):
        """Prune expired calendar events."""
        if os.path.exists(self.add_event_py_path):
            cmd = [sys.executable, self.add_event_py_path, "prune"]
            res = subprocess.run(cmd, capture_output=True, text=True)
            try:
                return json.loads(res.stdout)
            except Exception:
                return {"ok": False, "error": res.stderr.strip() or res.stdout.strip()}
        return {"ok": False, "error": "add_event.py not found (remote pruning runs automatically during add)"}

    # -------------------------------------------------------------------------
    # Timings Control
    # -------------------------------------------------------------------------
    def get_timings(self):
        """Get display timings."""
        msg = self.get_message()
        if isinstance(msg, dict):
            t = msg.get("timings")
            if t and isinstance(t, dict):
                return t
        return DEFAULT_TIMINGS.copy()

    def set_timings(self, timings_dict):
        """Set display timings."""
        if self.is_remote:
            if not self.pin:
                return {"ok": False, "error": "Admin PIN required (pass --pin or set AGEDASHI_PIN)"}
            return self._http_req(
                "/admin/timings",
                method="POST",
                headers={"X-Pin": self.pin},
                data={"timings": timings_dict},
            )

        curr = self.get_message()
        if isinstance(curr, dict) and "error" in curr:
            curr = {}
        curr_t = curr.get("timings") or {}
        curr_t.update(timings_dict)

        data = {
            "text": curr.get("text", ""),
            "expires": curr.get("expires"),
            "photos": curr.get("photos", []),
            "timings": curr_t,
        }
        try:
            tmp = self.message_json_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            os.replace(tmp, self.message_json_path)
            return {"ok": True, "timings": curr_t}
        except Exception as e:
            return {"ok": False, "error": f"Failed to write timings: {e}"}

    # -------------------------------------------------------------------------
    # Refresh
    # -------------------------------------------------------------------------
    def refresh(self, mock=False, extra_args=None):
        """Trigger fetch.py to immediately rebuild data.json."""
        if not self.fetch_py_path:
            return {"ok": False, "error": "fetch.py not found"}
        cmd = [sys.executable, self.fetch_py_path]
        if mock:
            cmd.append("--mock")
        if extra_args:
            cmd.extend(extra_args)
        res = subprocess.run(cmd, cwd=os.path.dirname(self.fetch_py_path), capture_output=True, text=True)
        if res.returncode == 0:
            return {"ok": True, "message": "Dashboard data refreshed successfully"}
        return {"ok": False, "error": res.stderr.strip() or f"fetch.py exited with code {res.returncode}"}


# =============================================================================
# CLI Formatters
# =============================================================================
def print_status(client, as_json=False):
    data = client.get_data()
    msg = client.get_message()

    if as_json:
        combined = {"data": data, "message": msg}
        print(json.dumps(combined, indent=2))
        return

    print("=" * 60)
    print("AGEDASHI DASHBOARD STATUS")
    print("=" * 60)

    # 1. Timestamps & Alerts
    upd = data.get("updated") or "Unknown"
    advice = data.get("advice") or ""
    print(f"Updated:  {upd}")
    if advice:
        print(f"\nALERT:    {advice}")

    # 2. Weather
    w = data.get("weather") or {}
    curr_temp = w.get("temp")
    curr_code = w.get("code")
    curr_desc = WMO_CODES.get(curr_code, f"Code {curr_code}")
    cloud = w.get("cloud")
    day_str = "Day" if w.get("is_day") == 1 else "Night"
    print(f"\nWEATHER:  {curr_temp}°C, {curr_desc} ({cloud}% cloud, {day_str})")
    days = w.get("days") or []
    if days:
        for d in days[:3]:
            d_date = d.get("date")
            tmax = d.get("tmax")
            tmin = d.get("tmin")
            code = d.get("code")
            desc = WMO_CODES.get(code, "")
            gust = d.get("gust")
            rain = d.get("rain")
            print(f"  • {d_date}: {tmin}°C - {tmax}°C, {desc} (Rain: {rain}mm, Gust: {gust}km/h)")

    # 3. Solar & A/C
    s = data.get("solar") or {}
    ac = data.get("aircon") or {}
    if s.get("soc") is not None:
        soc = s.get("soc")
        pv = s.get("pv")
        load = s.get("load_kw")
        charge = s.get("charge_kw")
        today = s.get("today")
        flow = f"+{charge} kW (charging)" if (charge or 0) >= 0 else f"{charge} kW (discharging)"
        print(f"\nSOLAR:    Battery {soc}%, PV {pv} kW, House Load {load} kW, Flow {flow}")
        print(f"          Today's Harvest: {today} kWh")
        ac_state = (ac.get("state") or "N/A").upper()
        ac_reason = ac.get("reason") or ""
        print(f"A/C:      [{ac_state}] - {ac_reason}")
    else:
        print("\nSOLAR:    Disabled or unreachable")

    # 4. Banner Announcement
    announcement = msg.get("text") or ""
    exp = msg.get("expires")
    if announcement:
        exp_label = f" (expires {exp})" if exp else ""
        print(f"\nBANNER:   \"{announcement}\"{exp_label}")
    else:
        print("\nBANNER:   None")

    # 5. Events
    events = data.get("events") or []
    print(f"\nEVENTS:   {len(events)} upcoming events in window")
    for ev in events[:5]:
        time_lbl = f" at {ev['time']}" if ev.get("time") else " (All day)"
        print(f"  • {ev.get('date')}{time_lbl}: {ev.get('title')}")
    if len(events) > 5:
        print(f"  ... and {len(events) - 5} more")

    print("=" * 60)


def print_weather(client, as_json=False):
    data = client.get_data()
    w = data.get("weather") or {}
    if as_json:
        print(json.dumps(w, indent=2))
        return

    curr_temp = w.get("temp")
    curr_code = w.get("code")
    curr_desc = WMO_CODES.get(curr_code, f"Code {curr_code}")
    cloud = w.get("cloud")
    day_str = "Day" if w.get("is_day") == 1 else "Night"

    print(f"Current: {curr_temp}°C, {curr_desc} ({cloud}% cloud, {day_str})\n")
    print(f"{'DATE':<12} {'MIN/MAX':<14} {'GUST':<10} {'RAIN':<8} {'CONDITION'}")
    print("-" * 60)
    for d in w.get("days") or []:
        t_range = f"{d.get('tmin')} / {d.get('tmax')}°C"
        gust = f"{d.get('gust')} km/h"
        rain = f"{d.get('rain')} mm"
        desc = WMO_CODES.get(d.get("code"), "")
        print(f"{d.get('date'):<12} {t_range:<14} {gust:<10} {rain:<8} {desc}")


def print_solar(client, as_json=False):
    data = client.get_data()
    s = data.get("solar") or {}
    ac = data.get("aircon") or {}
    if as_json:
        print(json.dumps({"solar": s, "aircon": ac}, indent=2))
        return

    if s.get("soc") is None:
        print("Solar inverter is not configured or offline.")
        return

    charge = s.get("charge_kw") or 0.0
    status = "CHARGING" if charge > 0.05 else ("DISCHARGING" if charge < -0.05 else "IDLE")
    print(f"Battery:       {s.get('soc')}% ({status})")
    print(f"Battery Flow:  {charge} kW")
    print(f"Solar PV:      {s.get('pv')} kW")
    print(f"House Load:    {s.get('load_kw')} kW")
    print(f"Today Harvest: {s.get('today')} kWh")
    print(f"A/C Verdict:   [{ac.get('state', '').upper()}] - {ac.get('reason')}")


# =============================================================================
# Main CLI Parser
# =============================================================================
def build_parser():
    parser = argparse.ArgumentParser(description="Agedashi Dashboard Unified Companion CLI")
    parser.add_argument("--url", help="Base URL of Agedashi dashboard (enables HTTP mode, e.g. http://192.168.1.50)")
    parser.add_argument("--token", help="Agent Bearer token for /events HTTP API")
    parser.add_argument("--pin", help="Admin 6-digit PIN for /admin/ HTTP API")
    parser.add_argument("--config", help="Path to config.json (auto-detected if omitted)")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON")

    subparsers = parser.add_subparsers(dest="command", required=True)

    # 1. status
    subparsers.add_parser("status", help="Show full dashboard status and telemetry")

    # 2. weather
    subparsers.add_parser("weather", help="Show weather forecast and conditions")

    # 3. solar
    subparsers.add_parser("solar", help="Show solar generation, battery status, and A/C recommendation")

    # 4. message
    p_msg = subparsers.add_parser("message", help="Get or update banner announcement message")
    msg_sub = p_msg.add_subparsers(dest="msg_action", required=True)
    msg_sub.add_parser("get", help="Get current banner message")
    p_mset = msg_sub.add_parser("set", help="Set banner message")
    p_mset.add_argument("text", help="Announcement text (max 200 chars)")
    p_mset.add_argument("--expires", help="Local expiry date/time (YYYY-MM-DDTHH:MM)")
    msg_sub.add_parser("clear", help="Clear banner message")

    # 5. events
    p_ev = subparsers.add_parser("events", help="Manage calendar events")
    ev_sub = p_ev.add_subparsers(dest="ev_action", required=True)
    ev_sub.add_parser("list", help="List scheduled events")
    p_eadd = ev_sub.add_parser("add", help="Add calendar event")
    p_eadd.add_argument("--title", required=True, help="Event title")
    p_eadd.add_argument("--date", required=True, help="Date (YYYY-MM-DD)")
    p_eadd.add_argument("--time", help="Time (HH:MM in local timezone)")
    p_eadd.add_argument("--duration", type=int, help="Duration in minutes (default 60)")
    p_eadd.add_argument("--note", help="Event description or note")
    p_edel = ev_sub.add_parser("delete", help="Delete event by UID")
    p_edel.add_argument("--uid", required=True, help="Event UID")
    ev_sub.add_parser("prune", help="Prune expired events")

    # 6. timings
    p_tim = subparsers.add_parser("timings", help="Get or set screen display durations")
    tim_sub = p_tim.add_subparsers(dest="tim_action", required=True)
    tim_sub.add_parser("get", help="Get current display durations")
    p_tset = tim_sub.add_parser("set", help="Set display durations in seconds")
    for scr in ["dash", "date", "calendar", "weather", "events", "battery", "message", "photo"]:
        p_tset.add_argument(f"--{scr}", type=int, help=f"Duration for {scr} screen (seconds)")

    # 7. photos
    p_pho = subparsers.add_parser("photos", help="Inspect slideshow photos")
    pho_sub = p_pho.add_subparsers(dest="pho_action", required=True)
    pho_sub.add_parser("list", help="List slideshow photos")

    # 8. refresh
    p_ref = subparsers.add_parser("refresh", help="Trigger fetch.py to immediately refresh data.json")
    p_ref.add_argument("--mock", action="store_true", help="Run with mock data offline")

    return parser


def main(argv=None):
    parser = build_parser()
    args, unknown = parser.parse_known_args(argv)

    client = AgedashiClient(
        url=args.url,
        token=args.token,
        pin=args.pin,
        config_path=args.config,
    )

    if args.command == "status":
        print_status(client, as_json=args.json)

    elif args.command == "weather":
        print_weather(client, as_json=args.json)

    elif args.command == "solar":
        print_solar(client, as_json=args.json)

    elif args.command == "message":
        if args.msg_action == "get":
            res = client.get_message()
            if args.json:
                print(json.dumps(res, indent=2))
            else:
                txt = res.get("text") or "(None)"
                exp = res.get("expires") or "Never"
                print(f"Banner Text: {txt}")
                print(f"Expires:     {exp}")
        elif args.msg_action == "set":
            res = client.set_message(args.text, expires_local=args.expires)
            print(json.dumps(res) if args.json else (res.get("error") or "Message updated successfully."))
            if not res.get("ok", True):
                sys.exit(1)
        elif args.msg_action == "clear":
            res = client.clear_message()
            print(json.dumps(res) if args.json else (res.get("error") or "Message cleared."))
            if not res.get("ok", True):
                sys.exit(1)

    elif args.command == "events":
        if args.ev_action == "list":
            res = client.list_events()
            if args.json:
                print(json.dumps(res, indent=2))
            else:
                events = res.get("events", [])
                if not events:
                    print("No upcoming agent events scheduled.")
                else:
                    print(f"{len(events)} Scheduled Agent Event(s):\n")
                    for ev in events:
                        t = f" at {ev['time']}" if ev.get("time") else " (All day)"
                        dur = f" [{ev['duration']}m]" if ev.get("duration") and ev.get("time") else ""
                        note = f"\n    Note: {ev['note']}" if ev.get("note") else ""
                        print(f"• {ev.get('date')}{t}{dur}: {ev.get('title')}{note}")
                        print(f"  UID: {ev.get('uid')}")
        elif args.ev_action == "add":
            res = client.add_event(
                title=args.title,
                date_str=args.date,
                time_str=args.time,
                duration=args.duration,
                note=args.note,
            )
            print(json.dumps(res) if args.json else (f"Event created with UID: {res.get('uid')}" if res.get("ok") else res.get("error")))
            if not res.get("ok"):
                sys.exit(1)
        elif args.ev_action == "delete":
            res = client.delete_event(args.uid)
            print(json.dumps(res) if args.json else (f"Deleted event: {res.get('deleted')}" if res.get("ok") else res.get("error")))
            if not res.get("ok"):
                sys.exit(1)
        elif args.ev_action == "prune":
            res = client.prune_events()
            print(json.dumps(res) if args.json else (f"Pruned {res.get('pruned', 0)} expired event(s)" if res.get("ok") else res.get("error")))
            if not res.get("ok"):
                sys.exit(1)

    elif args.command == "timings":
        if args.tim_action == "get":
            res = client.get_timings()
            if args.json:
                print(json.dumps(res, indent=2))
            else:
                print("Screen Display Timings (seconds):")
                for k, v in res.items():
                    print(f"  • {k:<12}: {v}s")
        elif args.tim_action == "set":
            updates = {}
            for scr in ["dash", "date", "calendar", "weather", "events", "battery", "message", "photo"]:
                val = getattr(args, scr)
                if val is not None:
                    updates[scr] = val
            if not updates:
                sys.exit("Error: No screen durations provided to set")
            res = client.set_timings(updates)
            print(json.dumps(res) if args.json else ("Timings updated successfully." if res.get("ok") else res.get("error")))
            if not res.get("ok"):
                sys.exit(1)

    elif args.command == "photos":
        if args.pho_action == "list":
            msg = client.get_message()
            photos = msg.get("photos", []) if isinstance(msg, dict) else []
            if args.json:
                print(json.dumps({"photos": photos}, indent=2))
            else:
                print(f"{len(photos)} Slideshow Photo(s):")
                for p in photos:
                    print(f"  • {p}")

    elif args.command == "refresh":
        res = client.refresh(mock=args.mock, extra_args=unknown)
        print(json.dumps(res) if args.json else (res.get("message") or res.get("error")))
        if not res.get("ok"):
            sys.exit(1)


if __name__ == "__main__":
    main()
