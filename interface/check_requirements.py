"""Compare what each job asks for with your base CVs. Claude judges; this script refuses anything it cannot prove.

Usage:
    python check_requirements.py todo [--days 3] [--ids ID ...]   list the unchecked roles in real/todo.txt
    python check_requirements.py save                             verify real/answers.json, add it to real/checks.json

What "save" insists on:
  - a match or part match quotes words that really are on one line of a base CV
  - a number in a note appears in the CV or in the requirement
A role with any problem is refused as a whole and stays "Not checked against your CV yet".
It cannot prove that a quote is a good reason for a tick: that part is Claude's judgement.

Writes only inside real/. Reads your base CVs ("base_cvs" in config.json) and the local copy of the sheet; never changes a CV.
"""
import argparse
import json
import re
import sys
from datetime import date, datetime, timedelta

import docx

from import_sheets import load, save
from paths import REAL, base_cvs
from server import from_advert

VERDICTS = {"met", "part", "gap", "unknown", "info"}
PRIVATE = re.compile(r"@|\+?\d[\d ]{7,}\d")  # email addresses and phone numbers never reach the page


def squash(text):
    """Same words, same case-insensitive form, whatever the spacing, dashes or quote marks."""
    text = text.translate(str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-", "\u2060": None, "\u200b": None}))
    return re.sub(r"\s+", " ", text).strip().lower()


def cv_lines():
    lines = {}
    for path in base_cvs():
        doc = docx.Document(str(path))
        paragraphs = doc.paragraphs + [p for t in doc.tables for row in t.rows for cell in row.cells for p in cell.paragraphs]
        for p in paragraphs:
            for line in p.text.splitlines():
                if line.strip():
                    lines.setdefault(squash(line), line.strip())
    if not lines:
        sys.exit("ERROR no base CV could be read, so nothing was changed. Check base_cvs in config.json")
    return lines


def quoted(quote, texts):
    """True if the quote is whole words from a single one of the texts."""
    q = squash(quote)
    return len(q) >= 3 and any(re.search(r"(?<!\w)" + re.escape(q) + r"(?!\w)", t) for t in texts)


# ---------- todo ----------

def still_true(check, cv):
    return all(quoted(p["quote"], cv) for p in check["points"] if p.get("quote"))


def todo(days, ids):
    cv, roles, checks = cv_lines(), load(REAL / "roles.json", {"roles": []})["roles"], load(REAL / "checks.json", {})
    # A quote that is no longer on any base CV proves nothing, so that role is checked again.
    stale = {i for i, c in checks.items() if not still_true(c, cv)}
    since = (date.today() - timedelta(days=days - 1)).isoformat()
    chosen = [r for r in roles if (r["id"] in ids if ids else r["found"] >= since and r["id"] not in checks or r["id"] in stale)]
    if stale:
        save(REAL / "checks.json", {i: c for i, c in checks.items() if i not in stale})
        print(f"NOTE  {len(stale)} checked role(s) quoted words no longer on a base CV; they are listed again")
    out, count = ["BASE CV LINES (quote from these only)", *cv.values(), "", "ROLES"], 0
    for r in chosen:
        block = ["", f"### {r['id']}", f"{r['title']} | {r['employer']} | {r['location']} | {r['match']}%"]
        points = from_advert(r.get("requirements"))["requirements"]
        block += [f"{n}. [{p['label']}] {p['text']}" for n, p in enumerate(points)]
        if points:
            out += block
            count += 1
    (REAL / "todo.txt").write_text("\n".join(out), encoding="utf-8")
    print(f"TODO: {count} role(s) to check, {len(chosen) - count} without saved requirements. See real/todo.txt")


# ---------- save ----------

def verify(role, answer, cv):
    """The check to store, or ValueError naming the first thing that cannot be proved."""
    points = from_advert(role.get("requirements"))["requirements"]
    if set(answer["points"]) != {str(n) for n in range(len(points))}:
        raise ValueError("every numbered requirement needs exactly one answer")
    given = [{**answer["points"][str(n)], "label": p["label"], "text": p["text"]} for n, p in enumerate(points)]
    stored, cv_text = [], " ".join(cv)
    for p in given:
        text, verdict, quote, note = p["text"], p["verdict"], p.get("quote", ""), p.get("note", "")
        where = f'"{text[:50]}"'
        if verdict not in VERDICTS:
            raise ValueError(f"{where}: unknown verdict")
        if verdict in ("met", "part") and not quote:
            raise ValueError(f"{where}: {verdict} needs a CV quote")
        if verdict in ("part", "unknown") and not note:
            raise ValueError(f"{where}: {verdict} needs a note")
        if quote and not quoted(quote, cv):
            raise ValueError(f'{where}: "{quote[:60]}" is not on a base CV')
        if len(quote) > 160 or len(note) > 110 or len(text) > 220 or PRIVATE.search(quote + note + text) or "\u2014" in note + text:
            raise ValueError(f"{where}: too long, or holds contact details or a long dash")
        for number in re.findall(r"\d+", note):
            if not re.search(rf"(?<!\d){number}(?!\d)", cv_text + " " + text):
                raise ValueError(f"{where}: the note's number {number} is not on the CV or in the requirement")
        stored.append({k: v for k, v in (("label", p["label"]), ("text", text), ("verdict", verdict), ("quote", quote), ("note", note)) if v})
    return {"checked": datetime.now().isoformat(timespec="minutes"), "points": stored}


def save_answers():
    cv = cv_lines()
    roles = {r["id"]: r for r in load(REAL / "roles.json", {"roles": []})["roles"]}
    checks, refused = load(REAL / "checks.json", {}), 0
    answers = load(REAL / "answers.json", {})
    for role_id, answer in answers.items():
        try:
            if role_id not in roles:
                raise ValueError("this role is not in the local copy")
            checks[role_id] = verify(roles[role_id], answer, cv)
        except (ValueError, KeyError, TypeError, AttributeError, OSError) as e:
            refused += 1
            print(f"REFUSED {role_id}: {e if isinstance(e, ValueError) else type(e).__name__ + ' ' + str(e)}")
    save(REAL / "checks.json", checks)
    print(f"CHECKS: {len(answers) - refused} saved, {refused} refused, {len(checks)} roles checked in total")
    return 1 if refused else 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="job", required=True)
    t = sub.add_parser("todo")
    t.add_argument("--days", type=int, default=3)
    t.add_argument("--ids", nargs="*", default=[])
    sub.add_parser("save")
    a = ap.parse_args()
    return save_answers() if a.job == "save" else todo(a.days, a.ids)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
