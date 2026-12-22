"""Tests for the web interface: python interface/tests/test_interface.py

Everything runs on fictional data in a temporary copy of the repo, so your own files are never touched.
"""
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from datetime import date, timedelta
from xml.sax.saxutils import escape

import docx

SOURCE = pathlib.Path(__file__).resolve().parents[2]
WORK = tempfile.TemporaryDirectory()
REPO = pathlib.Path(WORK.name).resolve() / "repo"
REPO.mkdir()
for name in ("config.py", "verify_cv.py"):
    shutil.copy(SOURCE / name, REPO)
shutil.copytree(SOURCE / "interface", REPO / "interface", ignore=shutil.ignore_patterns("real", "tests", "__pycache__"))
sys.path.insert(0, str(REPO / "interface"))
import check_requirements  # noqa: E402
import import_sheets  # noqa: E402
import server  # noqa: E402

TODAY = date.today().isoformat()
OLD = (date.today() - timedelta(days=40)).isoformat()
BASE = ["NILA VERRANE", "Marketing Manager", "Colombo | nila@verrane.example", "Professional Summary",
        "Marketing manager with 8 years of experience in search, social and email campaigns for software companies.",
        "Key Skills", "Paid Search", "SEO", "Professional Experience", "Marketing Manager, Pinderly Software | March 2023 - Present",
        "Runs Google Ads campaigns from brief to monthly report.", "Education", "Diploma in Marketing, Kelmora College, 2017"]
NEEDS = "Experience: 5 years in marketing\nSkills/tools: Google Ads; Adobe Photoshop\nResponsibilities: run campaigns\nApply instructions: write to pat@tessaro.example"


def word(path, lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = docx.Document()
    for line in lines:
        doc.add_paragraph(line)
    doc.save(path)


def workbook(path, tabs):
    """A small .xlsx file, laid out like a Google Sheets download."""
    main, rel = "http://schemas.openxmlformats.org/spreadsheetml/2006/main", "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    cell = lambda col, row, v: (f'<c r="{chr(65 + col)}{row}"><v>{v}</v></c>' if isinstance(v, (int, float)) else
                                f'<c r="{chr(65 + col)}{row}" t="inlineStr"><is><t>{escape(v)}</t></is></c>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook xmlns="{main}" xmlns:r="{rel}"><sheets>' + "".join(
            f'<sheet name="{t}" sheetId="{i}" r:id="r{i}"/>' for i, t in enumerate(tabs, 1)) + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", "<Relationships>" + "".join(
            f'<Relationship Id="r{i}" Target="worksheets/s{i}.xml"/>' for i in range(1, len(tabs) + 1)) + "</Relationships>")
        for i, rows in enumerate(tabs.values(), 1):
            z.writestr(f"xl/worksheets/s{i}.xml", f'<worksheet xmlns="{main}"><sheetData>' + "".join(
                f'<row r="{n}">' + "".join(cell(c, n, v) for c, v in enumerate(row) if v != "") + "</row>" for n, row in enumerate(rows, 1))
                + "</sheetData></worksheet>")


def run(script, *args):
    return subprocess.run([sys.executable, "-B", str(REPO / "interface" / script), *args], capture_output=True, text=True, encoding="utf-8")


class Interface(unittest.TestCase):
    """The tests run in name order, like a first day: nothing there, an import, a CV check, the ticks, then the page."""

    def test_1_first_start_without_any_data(self):
        self.assertFalse(server.REAL.exists())
        today = server.RealData().today()
        self.assertEqual((today["updated"], today["today"], today["runs"]), (None, [], []))
        self.assertEqual(server.RealData().history(), {"days": []})

    def test_2_import(self):
        base, tailored = REPO / "my cvs" / "Marketing_Manager.docx", REPO / "cvs" / TODAY / "CV_Nila_Verrane_Digital_Lead_Łódź.docx"
        word(base, BASE)
        word(tailored, [BASE[0], "Digital Marketing Lead", *BASE[2:4], BASE[4].replace("search, social", "Photoshop, search"), *BASE[5:]])
        tailored.with_suffix(".pdf").write_bytes(b"%PDF-1.4 fictional")
        (REPO / "outside.pdf").write_bytes(b"%PDF-1.4 not a tailored CV")
        (REPO / "config.json").write_text(json.dumps({"name": "Nila Verrane", "base_cvs": ["my cvs"]}), encoding="utf-8")
        sites = REPO / "sites"
        sites.mkdir()
        (sites / "sites.json").write_text(json.dumps([{"id": "acme", "name": "Acme Careers"}, {"id": "b", "name": "Board B"}]), encoding="utf-8")
        (sites / "latest.json").write_text(json.dumps([{}] * 5), encoding="utf-8")
        (sites / "status.json").write_text(json.dumps({"checked": TODAY + "T08:15", "sites": {}}), encoding="utf-8")
        head = import_sheets.LAYOUT
        row = lambda ref, score, cv="", needs="", found=TODAY: [found, f"acme:{ref}", f"Role {ref}", "Tessaro Homes", "", "Colombo", "2099-01-31", score, "Fits",
                                                                "https://tessaro.example/job", cv, "jobs@tessaro.example", "Application", "Dear Hiring Team,", needs]
        sheet = REPO / "sheet.xlsx"
        workbook(sheet, {TODAY: [head, row("101", 72, str(tailored.with_suffix(".pdf")), NEEDS), row("102", 0.55), row("103", 64, str(REPO / "outside.pdf"))],
                         OLD: [head[:14], row("001", 90, found=OLD)[:14]]})
        done = run("import_sheets.py", "--sheet", str(sheet), "--status", "succeeded")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        roles = {r["id"]: r for r in server.RealData().read("roles.json", {})["roles"]}
        self.assertEqual({i: (r["match"], r["cv"]) for i, r in roles.items()},
                         {"acme:101": (72, "ready"), "acme:102": (55, "none"), "acme:103": (64, "missing")})  # the 40 day old tab is left out
        run_today = server.RealData().history()["days"][0]["runs"][0]
        self.assertEqual({k: run_today[k] for k in ("state", "found", "left", "added", "cvs")}, {"state": "ok", "found": 5, "left": 2, "added": 3, "cvs": 2})

    def test_3_bad_sheet_keeps_the_last_good_copy(self):
        (REPO / "bad.xlsx").write_text("not a workbook")
        self.assertEqual(run("import_sheets.py", "--sheet", str(REPO / "bad.xlsx")).returncode, 1)
        copy = server.RealData().read("roles.json", {})
        self.assertEqual(len(copy["roles"]), 3)
        self.assertIn("were not updated", copy["sources"]["Job sites"]["notes"][0])

    def test_4_cv_check(self):
        checks = server.RealData().checks()
        self.assertEqual(list(checks), ["acme:101"])
        check = checks["acme:101"]
        self.assertEqual((check["base_name"], check["result"]), ("Marketing Manager", "pass"))
        self.assertIn("Photoshop", check["findings"][0]["text"])  # not on the base CV
        self.assertEqual(sum(r["kind"] == "changed" for r in check["rows"]), 2)

    def test_5_requirements(self):
        self.assertIn("TODO: 1 role(s)", run("check_requirements.py", "todo").stdout)
        answers = server.REAL / "answers.json"
        points = {"0": {"verdict": "met", "quote": "8 years of experience"}, "1": {"verdict": "met", "quote": "Runs Google Ads campaigns"},
                  "2": {"verdict": "met", "quote": "Expert in Adobe Photoshop"}}
        answers.write_text(json.dumps({"acme:101": {"points": points}}), encoding="utf-8")
        refused = run("check_requirements.py", "save")
        self.assertEqual(refused.returncode, 1)
        self.assertIn("is not on a base CV", refused.stdout)
        points["2"] = {"verdict": "gap"}
        answers.write_text(json.dumps({"acme:101": {"points": points}}), encoding="utf-8")
        self.assertEqual(run("check_requirements.py", "save").returncode, 0)
        role = next(r for r in server.RealData().today()["today"] if r["id"] == "acme:101")
        self.assertEqual([p["verdict"] for p in role["requirements"]], ["met", "met", "gap"])
        self.assertNotIn("pat@tessaro.example", json.dumps(role))

    def test_6_server(self):
        for data in (server.RealData(), server.DemoData()):
            web = server.Server(("127.0.0.1", 0), server.Handler)
            port = web.server_address[1]
            web.data, web.allowed_hosts = data, {f"127.0.0.1:{port}"}
            threading.Thread(target=web.serve_forever, daemon=True).start()
            here = f"http://127.0.0.1:{port}"

            def ask(path, body=None, **headers):
                request = urllib.request.Request(here + path, data=body and json.dumps(body).encode(), headers=headers)
                try:
                    with urllib.request.urlopen(request, timeout=30) as reply:
                        return reply.status, reply.read()
                except urllib.error.HTTPError as e:
                    with e:
                        return e.code, e.read()

            for path in ("/", "/style.css", "/app.js", "/cv.js", "/history.js", "/api/today", "/api/history", "/api/checks"):
                self.assertEqual(ask(path)[0], 200, path)
            role = json.loads(ask("/api/today")[1])["today"][0]
            self.assertTrue(ask(f"/cv?id={role['id']}")[1].startswith(b"%PDF"))
            for path in ("/config.json", "/../config.json", "/real/roles.json", "/cv?id=../config"):
                self.assertEqual(ask(path)[0], 404, path)
            self.assertEqual(ask("/api/today", Host="evil.example")[0], 403)
            change = {"id": role["id"], "status": "Reviewed"}
            self.assertEqual(ask("/api/status", change)[0], 403)  # no Origin header: not from this page
            self.assertEqual(ask("/api/status", {**change, "status": "Sent"}, Origin=here)[0], 400)
            self.assertEqual(ask("/api/status", change, Origin=here)[0], 200)
            web.shutdown()
            web.server_close()
        self.assertEqual(server.RealData().statuses["acme:101"]["status"], "Reviewed")

    def test_7_sites(self):
        sites, head = REPO / "sites", import_sheets.LAYOUT
        workbook(REPO / "two.xlsx", {TODAY: [head, *([TODAY, ref, f"Role {ref}", "Acme", source, "Remote", "", 70, "Fits", "https://acme.example/1"] for ref, source in
                                                     (("acme:101", ""), ("b:9", ""), ("old:1", "A board I left"), ("mine", "")))]})

        def bring_in(checked, problem=None):
            (sites / "status.json").write_text(json.dumps({"checked": checked + "T08:15", "sites": {"b": {"name": "Board B", "problem": problem}}}), encoding="utf-8")
            done = run("import_sheets.py", "--sheet", str(REPO / "two.xlsx"), "--status", "succeeded")
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            return server.RealData()
        data = bring_in(TODAY)
        roles = {r["id"]: r for r in data.today()["today"]}
        self.assertEqual({i: r["site"] for i, r in roles.items()}, {"acme:101": "Acme Careers", "b:9": "Board B", "old:1": "A board I left", "mine": ""})
        self.assertEqual(roles["acme:101"]["status"], "Reviewed")
        self.assertEqual(data.history()["days"][0]["runs"][0]["found"], 5)
        data = bring_in(TODAY, "the page may have changed")
        self.assertIn("Board B could not be read properly: the page may have changed", data.today()["notes"])
        self.assertIsNone(data.history()["days"][0]["runs"][0]["found"])  # one site was not read, so the count would be too low
        (sites / "latest.json").unlink()  # the task ended well but never read the sites
        server.REAL.joinpath("runs.json").unlink()
        workbook(REPO / "two.xlsx", {TODAY: [head]})
        self.assertEqual(bring_in(OLD).history()["days"][0]["runs"][0]["state"], "missed")

    def test_8_sample_is_consistent(self):
        demo = server.DemoData()
        self.assertEqual({r["source"] for r in demo.raw["roles"]}, {r["source"] for r in demo.raw["runs"]})
        for role in demo.raw["roles"]:
            self.assertEqual(role["has_cv"], bool(demo.cv(role["id"]) and demo.cv(role["id"]).is_file()), role["id"])
        for d in demo.history()["days"]:
            for r in d["runs"]:
                self.assertTrue(r["found"] is None or r["found"] >= r["added"] >= r["cvs"], d)


if __name__ == "__main__":
    unittest.main()
