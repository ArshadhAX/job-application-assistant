"""Job Application Assistant: local, read-only web interface.

Usage:  python server.py --demo [--open]     fictional sample data, port 8478
        python server.py --real [--open]     your own roles, port 8477
        (from this folder, or double-click "Start Demo.bat" or "Start Assistant.bat")

Demo mode reads only the fictional records in demo/ and keeps statuses in memory,
so every start gives a clean set for screenshots and recordings.
Real mode reads the local copy in real/ (made by import_sheets.py) and saves your
statuses to real/statuses.json. The two modes are separate programs with separate addresses.

The server listens on 127.0.0.1 only. It cannot send email or submit applications.
The one pipeline script it runs is the CV fact checker (verify_cv.py), which only reads.
"""
import argparse
import json
import os
import re
import sys
import threading
import urllib.parse
import webbrowser
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv_check
from paths import CVS, HERE, REAL, REPO, base_cvs

HISTORY_DAYS = 14  # how far back the run history goes
NO_BASE = "No base CV was found, so tailored CVs cannot be checked. Set base_cvs in config.json."
PORTS = {"demo": 8478, "real": 8477}
STATUSES = ("New", "Reviewed", "Applied", "Skipped")

# The only files this server will ever hand to the browser.
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/cv.js": ("cv.js", "text/javascript; charset=utf-8"),
    "/history.js": ("history.js", "text/javascript; charset=utf-8"),
}


PUBLIC = ("id", "title", "employer", "location", "source", "site", "match", "why", "cv", "found", "closes", "closes_note", "status",
          "summary", "requirements")

# The lines of the "Job requirements" text that may be shown, and the heading each one gets.
# Everything else stays here, above all "Apply instructions", which often holds a person's email address.
REQUIREMENT_LINES = {"Experience": "Experience", "Education": "Education", "Skills/tools": "Skills and tools",
                     "Skills": "Skills and tools", "Seniority": "Seniority", "Location/mode": "Location"}


def from_advert(text):
    """Summary and requirement points as the bot saved them, with no verdicts: nothing has compared them with a CV yet."""
    summary, points = None, []
    for line in (text or "").splitlines():
        label, _, value = (part.strip() for part in line.partition(":"))
        if "@" in value or not value:
            continue
        if label == "Responsibilities" and not value.lower().startswith("not stated"):
            summary = value[0].upper() + value[1:]
        elif label in REQUIREMENT_LINES:
            for point in re.split(r";\s*(?![^()]*\))", value):  # not inside brackets
                point = point.strip(" .")
                if point and not re.search(r"^not stated|not stated$", point, re.I):
                    points.append({"label": REQUIREMENT_LINES[label], "text": point[0].upper() + point[1:]})
    return {"summary": summary, "requirements": points}


def with_check(role, check):
    """Add the verdicts check_requirements.py verified. A sheet requirement that has changed since loses its verdict."""
    base = from_advert(role.get("requirements"))
    known = {(p["label"], p["text"]): p for p in check["points"]} if check else {}
    return {**base, "requirements": [known.get((p["label"], p["text"]), p) for p in base["requirements"]]}


def today_view(roles, statuses, now):
    """Today's roles by score, then earlier ones still marked New whose closing date has not passed."""
    today = now.isoformat()
    new, earlier = [], []
    for r in roles:
        role = {k: r.get(k) for k in PUBLIC}
        role["status"] = statuses.get(r["id"], r.get("status", "New"))
        if r["found"] == today:
            new.append(role)
        elif role["status"] == "New" and (not r["closes"] or r["closes"] >= today):
            earlier.append(role)
    by_score = lambda r: (-r["match"], r["title"])
    return {"date": today, "statuses": STATUSES, "today": sorted(new, key=by_score), "earlier": sorted(earlier, key=by_score)}


def application(role, cv):
    """What you need to apply by hand. Sent for one role at a time, when it is opened."""
    link = role.get("link") or ""
    web = bool(re.fullmatch(r"https?://\S+", link))  # nothing else may become a clickable link
    return {"id": role["id"], "apply": role.get("apply") or "", "link": link if web else None, "link_text": "" if web else link,
            "subject": role.get("subject") or "", "letter": role.get("letter") or "", "cv_path": str(cv) if cv else None}


class DemoData:
    """Fictional roles. Dates are stored as day offsets so the sample always looks current."""

    def __init__(self):
        self.raw = json.loads((HERE / "demo" / "sample.json").read_text(encoding="utf-8"))
        self.statuses = {}
        self.lock = threading.Lock()

    def ids(self):
        return {r["id"] for r in self.raw["roles"]}

    def cv(self, role_id):
        role = next((r for r in self.raw["roles"] if r["id"] == role_id), None)
        return HERE / "demo" / "cvs" / f"{role_id}.pdf" if role and role["has_cv"] else None

    def application(self, role_id):
        return application({"id": role_id, **self.raw["applications"].get(role_id, {})}, self.cv(role_id))

    def history(self):
        """Fictional runs, newest first. Today is counted from the sample roles, so the screens always agree."""
        now, roles = date.today(), [r for r in self.raw["roles"] if r["found_days_ago"] == 0]
        today = [{"source": run["source"], "state": run["state"], "time": run["time"], "found": self.raw["found_today"][run["source"]],
                  "added": sum(r["source"] == run["source"] for r in roles),
                  "cvs": sum(r["source"] == run["source"] and r["has_cv"] for r in roles)} for run in self.raw["runs"]]
        days = [{"date": now.isoformat(), "runs": today}] + [
            {"date": (now - timedelta(days=d["days_ago"])).isoformat(), "runs": d["runs"]} for d in self.raw["history"]]
        return {"days": [{**d, "runs": [{**r, "left": None if r["found"] is None else r["found"] - r["added"]} for r in d["runs"]]} for d in days]}

    def checks(self):
        """Fictional CVs. Their checker lines are stored; the comparison is worked out here, as it will be for real CVs."""
        raw, now = json.loads((HERE / "demo" / "sample_cvs.json").read_text(encoding="utf-8")), datetime.now()
        out = {}
        for role_id, cv in raw["cvs"].items():
            base, ago = raw["bases"][cv["base"]], cv.get("base_changed_days_ago")
            out[role_id] = cv_check.view(base["name"], base["lines"], cv["lines"], "\n".join(cv["checker"]), checked=now.strftime("%H:%M"),
                                         base_changed=None if ago is None else (now.date() - timedelta(days=ago)).isoformat())
        return out

    def set_status(self, role_id, status):
        with self.lock:
            self.statuses[role_id] = status

    def today(self):
        now = date.today()
        day = lambda offset: None if offset is None else (now + timedelta(days=offset)).isoformat()
        roles = [{**r, "found": day(-r["found_days_ago"]), "closes": day(r["closes_in_days"]),
                  "cv": "ready" if r["has_cv"] else "none"} for r in self.raw["roles"]]
        with self.lock:
            view = today_view(roles, self.statuses, now)
        return {**view, "sample": True, "cv_check": True, "history": True, "updated": f"{now.isoformat()}T{self.raw['updated']}", "runs": self.raw["runs"], "notes": []}


class RealData:
    """Your roles, from the local copy of the sheet. The only file this ever writes is statuses.json."""

    def __init__(self):
        self.folder = REAL
        self.lock = threading.Lock()
        self.statuses = self.read("statuses.json", {})  # a damaged file stops the start, so it is never overwritten

    def read(self, name, default):
        path = self.folder / name
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default

    def ids(self):
        return {r["id"] for r in self.read("roles.json", {"roles": []})["roles"]}

    def role(self, role_id):
        return next(r for r in self.read("roles.json", {"roles": []})["roles"] if r["id"] == role_id)

    def cv(self, role_id):
        """The tailored CV, only if it is a PDF inside the cvs folder."""
        listed = self.role(role_id).get("cv_file")
        path = (REPO / listed).resolve() if listed else None
        inside = path and path.suffix.lower() == ".pdf" and CVS.resolve() in path.parents
        return path if inside and path.is_file() else None

    def application(self, role_id):
        return application(self.role(role_id), self.cv(role_id))

    def checks(self):
        """Run the fact checker again on every tailored CV and compare each with its base CV. Results are never saved."""
        bases = {}
        for path in base_cvs():
            try:
                bases[path] = cv_check.lines_of(path)
            except Exception:
                continue  # an unreadable base is left out; its CVs then show as not checked
        found = []
        for role in self.read("roles.json", {"roles": []})["roles"]:
            pdf = self.cv(role["id"]) if role["cv"] == "ready" else None
            word = pdf.with_suffix(".docx") if pdf else None
            try:
                lines = cv_check.lines_of(word) if word and word.is_file() else None
            except Exception:
                lines = None
            base = cv_check.closest(lines, bases) if lines else None
            if base:
                found.append((role["id"], base, word, lines))
        out, now = {}, datetime.now().strftime("%H:%M")
        for (role_id, base, word, lines), printed in zip(found, cv_check.run_checker([(b, w) for _, b, w, _ in found]) if found else []):
            edited = datetime.fromtimestamp(base.stat().st_mtime)
            out[role_id] = cv_check.view(base.stem.replace("_", " "), bases[base], lines, printed, checked=now,
                                         base_changed=edited.date().isoformat() if edited.timestamp() > word.stat().st_mtime else None)
        return out

    def set_status(self, role_id, status):
        with self.lock:
            changed = {**self.statuses, role_id: {"status": status, "changed": datetime.now().isoformat(timespec="seconds")}}
            tmp = self.folder / "statuses.tmp"
            tmp.write_text(json.dumps(changed, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, self.folder / "statuses.json")
            self.statuses = changed

    def today(self):
        now = date.today()
        copy = self.read("roles.json", None)
        if copy is None:
            return {**today_view([], {}, now), "sample": False, "updated": None, "runs": [], "notes": []}
        checks = self.read("checks.json", {})
        roles = [{**r, **with_check(r, checks.get(r["id"]))} for r in copy["roles"]]
        with self.lock:
            view = today_view(roles, {k: v["status"] for k, v in self.statuses.items()}, now)
        record = self.read("runs.json", {}).get(now.isoformat(), {})
        runs = []
        for source in copy["sources"]:
            listed = any(r["source"] == source for r in view["today"])
            runs.append({"source": source, **self.run_state(record.get(source), listed)})
        return {**view, "sample": False, "cv_check": True, "history": True, "updated": copy["imported"], "runs": runs,
                "notes": [n for s in copy["sources"].values() for n in s["notes"]] + ([] if base_cvs() else [NO_BASE])}

    def history(self):
        """One entry a day, newest first. Roles and CVs are counted from the sheet; the rest comes from the saved run records."""
        copy, records, now = self.read("roles.json", None), self.read("runs.json", {}), date.today()
        if copy is None:
            return {"days": []}
        days = []
        for ago in range(HISTORY_DAYS):
            day = (now - timedelta(days=ago)).isoformat()
            if day < copy["since"]:
                break
            runs = []
            for source in copy["sources"]:
                roles = [r for r in copy["roles"] if r["source"] == source and r["found"] == day]
                run = records.get(day, {}).get(source)
                if not run and not roles and len(copy["sources"]) > 1:
                    continue  # nothing is known about this source on that day; most likely it was not set up yet
                fetches = (run or {}).get("fetches") or {}
                counts = list(fetches.values())
                known = bool(counts) and None not in counts and run.get("listed") is not None and len(roles) <= run["listed"]
                found = sum(counts) if known else None
                runs.append({"source": source, "state": self.run_state(run, bool(roles))["state"], "time": " and ".join(sorted(fetches)) or None,
                             "found": found, "left": found - len(roles) if known and found >= len(roles) else None,
                             "added": len(roles), "cvs": sum(r["cv"] != "none" for r in roles)})
            if not runs:
                runs = [{"source": next(iter(copy["sources"])), "state": "unchecked", "time": None, "found": None, "left": None, "added": 0, "cvs": 0}]
            days.append({"date": day, "runs": runs})
        return {"days": days}

    @staticmethod
    def run_state(run, listed):
        """Say only what is known. No record means the import has not happened today, not that the run failed."""
        if not run:
            return {"state": "unchecked", "time": None}
        state = {"failed": "failed", "stopped": "failed", "running": "running", "needs_input": "waiting"}.get(run["status"])
        if not state:
            if not run["fetched"]:
                state = "missed"
            else:
                state = "ok" if listed else "empty" if run["status"] == "succeeded" else "unconfirmed"
        return {"state": state, "time": run["fetched"]}


class Handler(BaseHTTPRequestHandler):
    server_version = "JobApplicationAssistant"
    sys_version = ""

    def reply(self, code, body, ctype="application/json; charset=utf-8", filename=None):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        if filename:
            self.send_header("Content-Disposition", f'inline; filename="{re.sub(r"[^A-Za-z0-9._ -]", "_", filename)}"')
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'" if ctype == "application/pdf" else
                         "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                         "img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def local_host(self):
        """Refuse requests addressed to any other name, so a website cannot reach this server through DNS tricks."""
        return self.headers.get("Host", "") in self.server.allowed_hosts

    def do_GET(self):
        if not self.local_host():
            return self.reply(403, {"error": "This interface only answers on this computer."})
        if self.path == "/api/today":
            try:
                return self.reply(200, self.server.data.today())
            except (OSError, ValueError, KeyError, TypeError):
                return self.reply(500, {"error": "The local copy of your roles could not be read."})
        path, _, query = self.path.partition("?")
        if path in ("/api/role", "/cv"):
            return self.one_role(path, urllib.parse.parse_qs(query).get("id", [""])[0])
        if self.path in STATIC:
            name, ctype = STATIC[self.path]
            return self.reply(200, (HERE / "web" / name).read_bytes(), ctype)
        if self.path == "/api/history":
            try:
                return self.reply(200, self.server.data.history())
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                return self.reply(500, {"error": "The run history could not be read."})
        if self.path == "/api/checks":
            try:
                return self.reply(200, self.server.data.checks())
            except Exception:  # a damaged Word file can fail in many ways
                return self.reply(500, {"error": "The CV checks could not be read."})
        self.reply(404, {"error": "Not found"})

    def one_role(self, path, role_id):
        data = self.server.data
        try:
            if role_id not in data.ids():
                return self.reply(404, {"error": "Unknown role."})
            if path == "/api/role":
                return self.reply(200, data.application(role_id))
            cv = data.cv(role_id)
            if cv:
                return self.reply(200, cv.read_bytes(), "application/pdf", cv.name)
            return self.reply(404, b"There is no tailored CV file for this role.", "text/plain; charset=utf-8")
        except (OSError, ValueError, KeyError, TypeError):
            return self.reply(500, {"error": "The details of this role could not be read."})

    def do_POST(self):
        origin = self.headers.get("Origin", "")
        size = self.headers.get("Content-Length", "0")
        sent = self.rfile.read(int(size)) if size.isdigit() and int(size) <= 2000 else b""  # read it even if it is refused, or Windows may cut the connection
        if not self.local_host() or origin not in {f"http://{h}" for h in self.server.allowed_hosts}:
            return self.reply(403, {"error": "This interface only answers on this computer."})
        if self.path != "/api/status":
            return self.reply(404, {"error": "Not found"})
        try:
            body = json.loads(sent)
            role_id, status = body["id"], body["status"]
            if role_id not in self.server.data.ids() or status not in STATUSES:
                raise ValueError
        except (ValueError, KeyError, TypeError):
            return self.reply(400, {"error": "Unknown role or status."})
        try:
            self.server.data.set_status(role_id, status)
        except OSError:
            return self.reply(500, {"error": "The status could not be saved."})
        self.reply(200, {"id": role_id, "status": status})

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64  # a page asks for several files at once; the default of 5 can refuse some
    allow_reuse_address = False  # on Windows, reuse would let two copies share one port

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], ConnectionError):  # the browser moved on before the answer: not a fault
            super().handle_error(request, client_address)


def main():
    ap = argparse.ArgumentParser(description="Job Application Assistant (local only)")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--demo", action="store_true", help="use the fictional sample data")
    mode.add_argument("--real", action="store_true", help="use your own roles")
    ap.add_argument("--port", type=int, help="use another port, for example when something else has this one")
    ap.add_argument("--open", action="store_true", help="open the page in your browser")
    a = ap.parse_args()

    port = a.port or PORTS["demo" if a.demo else "real"]
    url = f"http://127.0.0.1:{port}/"  # not "localhost": Windows tries IPv6 first, which adds a delay
    try:
        server = Server(("127.0.0.1", port), Handler)
    except OSError:
        if a.open:
            webbrowser.open(url)
        sys.exit(f"Port {port} is already in use. The assistant is probably already running at {url}")
    if a.real:
        try:
            base_cvs()
        except (ValueError, TypeError, AttributeError):
            sys.exit("config.json could not be read. Look for a missing comma or quote mark, or a single backslash in a path.")
    try:
        server.data = DemoData() if a.demo else RealData()
    except ValueError:
        sys.exit("real/statuses.json is damaged, so nothing was started or changed. Ask Claude to look at that file.")
    server.allowed_hosts = {f"localhost:{port}", f"127.0.0.1:{port}"}
    print(f"Job Application Assistant, {'sample data' if a.demo else 'your roles'}: {url}")
    print("Close this window to stop it.", flush=True)
    if a.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
