"""Turn your downloaded Google Sheet (.xlsx) into the interface's local copy.

Usage:
    python import_sheets.py --sheet sheet.xlsx [--status succeeded]

The first import takes the last 14 days; later ones keep that start date, so your history builds up.
--status is how today's run ended, if you know it. Leave it out and the screen says only what the files can prove.

Only writes inside the real/ folder. It reads the bot's files but never changes or runs them, and it never
touches real/statuses.json (the statuses set in the interface).
If the sheet cannot be read, the last good copy is kept and the problem is reported.
Exit code 0 = imported, 1 = not.

A Job ID starts with the site the job came from, as in "acme:123" (see sites/track.py).
"""
import argparse
import json
import os
import re
import sys
from datetime import date, datetime, timedelta

import sheets
from paths import CVS, REAL, REPO

FIRST_DAYS = 14  # how many days the first import takes

# The columns DAILY_TASK.template.md writes, in order
LAYOUT = ["Date found", "Job ID", "Title", "Employer", "Source", "Location", "Closing date", "Match %", "Why it matches", "Link",
          "Tailored CV", "Send CV to", "Email subject", "Cover email", "Job requirements"]
# Sheet column -> field name in roles.json
FIELDS = {"Title": "title", "Employer": "employer", "Source": "site", "Location": "location", "Why it matches": "why", "Link": "link",
          "Send CV to": "apply", "Email subject": "subject", "Cover email": "letter", "Job requirements": "requirements"}
SOURCE = "Job sites"  # what the run is called on the page
SITES, FETCHED, SEEN, SITE_STATUS = (REPO / "sites" / f"{n}.json" for n in ("sites", "latest", "seen", "status"))
RUN_STATES = {"succeeded", "failed", "stopped", "running", "needs_input", "not_connected", "none"}
MONTH = r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"


class SheetError(Exception):
    pass


def load(path, default):
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else default


def save(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)  # the interface never sees a half-written file


def as_text(v):
    return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v).strip()


def as_date(v):
    """ISO date from a Google date number or a written date; None if there isn't exactly one to be found."""
    if isinstance(v, float):
        return (date(1899, 12, 30) + timedelta(days=int(v))).isoformat() if 40000 < v < 60000 else None
    m = re.search(r"\b(20\d\d)-(\d\d)-(\d\d)\b", v)
    try:
        if m:
            return date(*map(int, m.groups())).isoformat()
        m = re.search(MONTH + r"\w* (\d{1,2}),? (20\d\d)", v)
        if m:
            return datetime.strptime(" ".join(m.groups()), "%b %d %Y").date().isoformat()
    except ValueError:
        pass
    return None


def as_score(v):
    """66, '66%', 0.66 and '0.66' all mean 66."""
    try:
        n = float(str(v).replace("%", "").strip())
    except ValueError:
        return None
    n = n * 100 if 0 < n <= 1 else n
    return round(n) if 0 <= n <= 100 else None


def cv_state(cell):
    """('none' | 'ready' | 'missing', path inside the repo). Only PDF files in the cvs folder count."""
    if not cell:
        return "none", None
    path = (REPO / as_text(cell)).resolve()  # a full path stays as it is
    if path.suffix.lower() == ".pdf" and CVS.resolve() in path.parents and path.is_file():
        return "ready", path.relative_to(REPO).as_posix()
    return "missing", None


def read_sheet(path, since):
    layout = LAYOUT
    try:
        book = sheets.read(path)
    except Exception as e:
        raise SheetError(f"the downloaded file could not be read ({type(e).__name__})")
    tabs = sorted(t for t in book if re.fullmatch(r"20\d\d-\d\d-\d\d", t))
    if not tabs:
        raise SheetError("no dated tabs were found")
    roles, notes, ids = [], [], set()
    names = {s["id"]: s["name"] for s in load(SITES, [])}
    for tab in tabs:
        if tab < since:
            continue
        rows = book[tab]
        if not rows:
            continue
        header = [as_text(h) for h in rows[0]]
        # The first cell is allowed to be wrong and a whole header row may be blank (both happen).
        wrong = [h for h, want in zip(header[1:], layout[1:]) if h and h != want]
        if wrong or len(header) > len(layout):
            raise SheetError(f"tab {tab} has unexpected columns: {', '.join(wrong) or 'extra columns'}")
        if not header:
            notes.append(f"Tab {tab} has no header row; its columns were read in the usual order")
        for number, cells in enumerate(rows[1:], start=2):
            if not any(cells):
                continue
            row = dict(zip(layout, cells + [""] * (len(layout) - len(cells))))
            ref = as_text(row[layout[1]]).lstrip("'")
            score, found = as_score(row["Match %"]), as_date(row["Date found"])
            if not ref or not as_text(row["Title"]) or score is None or found != tab:
                notes.append(f"Tab {tab}, row {number} was left out: its ID, title, score or date is not usable")
                continue
            if ref in ids:
                notes.append(f"The sheet lists {ref} twice; the first one is shown")
                continue
            ids.add(ref)
            role = {"id": ref, "source": SOURCE, "found": found, "match": score}
            role.update({name: as_text(row[col]) for col, name in FIELDS.items() if col in row})
            site = ref.partition(":")[0]
            role["site"] = role["site"] or names.get(site, site if ":" in ref else "")
            closes = row["Closing date"]
            role["closes"] = as_date(closes)
            role["closes_note"] = "" if role["closes"] else as_text(closes)  # words that could not be turned into a date
            role["cv"], role["cv_file"] = cv_state(row["Tailored CV"])
            if role["cv"] == "missing":
                notes.append(f"The tailored CV listed for {role['title']} ({role['employer']}) is not where the sheet says")
            roles.append(role)
    seen = set(load(SEEN, {}).get("ids", []))
    unknown = [i for i in ids if i not in seen] if seen else []
    if unknown:
        notes.append(f"{len(unknown)} job ID(s) in the sheet were never fetched by the bot: {', '.join(unknown[:3])}")
    return roles, notes


def sites_ran_today():
    return str(load(SITE_STATUS, {}).get("checked", "")).startswith(date.today().isoformat())


def site_problems():
    """The tracked sites today's run could not read, in words."""
    if not sites_ran_today():
        return []
    return [f"{s['name']} could not be read properly: {s['problem']}" for s in load(SITE_STATUS, {}).get("sites", {}).values() if s.get("problem")]


def run_record(status, listed=None, earlier=None):
    """What this PC can prove about today's runs: when each fetch file was written, and how many new posts it held.

    A second run on the same day replaces the fetch file, so the fetches seen by earlier imports are kept.
    `listed` is how many of today's roles were in the sheet now: if more turn up later, a run was missed.
    """
    path, record = FETCHED, {"status": status, "fetched": None, "new_posts": None, "listed": listed,
                             "fetches": dict((earlier or {}).get("fetches", {}))}
    if path.exists():
        when = datetime.fromtimestamp(path.stat().st_mtime)
        if when.date() == date.today():
            record["fetched"] = when.strftime("%H:%M")
            try:
                record["new_posts"] = len(load(path, []))
                if site_problems():
                    record["new_posts"] = None  # some sites were not read, so the count would be too low
            except (ValueError, TypeError):
                pass
            record["fetches"][record["fetched"]] = record["new_posts"]
    return record


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--sheet", required=True, help="your downloaded sheet (.xlsx)")
    ap.add_argument("--status", default="unknown", choices=sorted(RUN_STATES), help="how today's run ended")
    a = ap.parse_args()

    REAL.mkdir(exist_ok=True)
    now, today = datetime.now(), date.today().isoformat()
    old = load(REAL / "roles.json", {"roles": [], "sources": {}})
    since = old.get("since") or (date.today() - timedelta(days=FIRST_DAYS - 1)).isoformat()
    failed = False
    try:
        roles, notes = read_sheet(a.sheet, since)
        notes += site_problems()
        gone = {r["id"] for r in old["roles"]} - {r["id"] for r in roles}
        if gone:
            notes.append(f"{len(gone)} role(s) from the last import are no longer in the sheet")
        updated = now.isoformat(timespec="minutes")
        print(f"OK    {len(roles)} roles since {since}")
    except SheetError as e:
        failed, roles, updated = True, old["roles"], old["sources"].get(SOURCE, {}).get("updated")
        notes = [f"Your roles were not updated: {e}. The last good copy is shown."]
        print(f"ERROR {e}; kept the last good copy ({len(roles)} roles)")
    for n in notes:
        print("NOTE ", n)
    save(REAL / "roles.json", {"imported": now.isoformat(timespec="minutes"), "since": since, "sources": {SOURCE: {"updated": updated, "notes": notes}}, "roles": roles})

    runs = load(REAL / "runs.json", {})
    status = a.status if sites_ran_today() or a.status != "succeeded" else "unknown"  # a run that never read the sites did not succeed
    runs[today] = {SOURCE: run_record(status, sum(r["found"] == today for r in roles), runs.get(today, {}).get(SOURCE))}
    save(REAL / "runs.json", runs)

    print("RESULT:", "NOT IMPORTED" if failed else "IMPORTED")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
