"""Tests for the CV builder and the fact-check: python test_cv.py

They use fictional CVs in a temporary folder, and skip the PDF, so they do not need Word.
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

import docx

REPO = pathlib.Path(__file__).resolve().parent
LONG = "Looked after a ward of patients, trained new colleagues, kept the records up to date and planned the weekly shifts together with two other senior nurses at the clinic."
BULLET = "Planned the move of the whole department to a new building, with every patient, record and machine in place before the first morning, together with the hospital's own team and two suppliers."


class Cvs(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = pathlib.Path(folder.name)
        for name in ("build_cv.py", "verify_cv.py", "config.py"):
            shutil.copy(REPO / name, self.dir)
        (self.dir / "docx_to_pdf.ps1").write_text("exit 0")

    def build(self, name, lines, title="Senior Nurse", summary="Nurse with 7 years on hospital wards.", headings=None):
        d = docx.Document()
        for line in lines:
            p = d.add_paragraph()
            for part in line if isinstance(line, tuple) else (line,):
                p.add_run(part)
        d.save(self.dir / "base.docx")
        (self.dir / "config.json").write_text(json.dumps({"name": name, **({"cv_headings": headings} if headings else {})}), encoding="utf-8")
        (self.dir / "spec.json").write_text(json.dumps({"base": "base.docx", "date": "2026-11-11", "title": title, "headline": title, "summary": summary}), encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
        done = subprocess.run([sys.executable, "-B", "build_cv.py", "spec.json"], cwd=self.dir, env=env, capture_output=True)
        out, made = done.stdout.decode("utf-8") + done.stderr.decode("utf-8", "replace"), list((self.dir / "cvs" / "2026-11-11").glob("*.docx"))
        return done.returncode, out, made[0].name if made else None, [p.text for p in docx.Document(made[0]).paragraphs] if made else []

    def cv(self, summary, skills="Key Skills"):
        return ["JANE DOE", "Nurse", "jane@doe.example | Toronto", "Professional Summary", summary, skills, "Wound care", "Professional Experience",
                "Nurse, Vallombre Clinic | March 2019 - Present", BULLET, "Education", "Diploma in Nursing, 2018"]

    def test_only_headline_and_summary_change(self):
        shapes = {"ordinary": self.cv(LONG), "unknown heading": self.cv(LONG, "Core Competencies"), "short summary": self.cv("Nurse with 7 years on wards."),
                  "summary with a bold word": self.cv(("Nurse with ", "7 years", " on hospital wards. " + LONG))}
        for what, lines in shapes.items():
            shutil.rmtree(self.dir / "cvs", ignore_errors=True)
            code, out, _, new = self.build("Jane Doe", lines, summary="Senior nurse who planned weekly shifts.")
            self.assertEqual(code, 0, what + out)
            old = ["".join(x) for x in lines]
            self.assertEqual(new, [old[0], "Senior Nurse", *old[2:4], "Senior nurse who planned weekly shifts.", *old[5:]], what)

    def test_a_summary_of_two_paragraphs(self):
        lines = self.cv(LONG)
        code, out, _, new = self.build("Jane Doe", [*lines[:5], LONG + " Again.", *lines[5:]])
        self.assertEqual((new[5], new[6:]), ("", lines[5:]), out)

    def test_other_alphabets(self):
        headings = ["Профиль", "Навыки", "Опыт работы", "Образование"]
        lines = ["ОЛЕНА ВЕРРАН", "Медсестра", "olena@verran.example", "ПРОФИЛЬ", "Медсестра с опытом 7 лет в клиниках.", "Навыки", "Уход", "Опыт работы", "Клиника Валломбр | 2019 - 2026", BULLET, "Образование", "Диплом, 2018"]
        code, out, name, new = self.build("Олена Верран", lines, "Старшая медсестра (Łódź)", "Старшая медсестра с опытом 7 лет.", headings)
        self.assertEqual((code, name), (0, "CV_Олена_Верран_Старшая_медсестра_Łódź.docx"), out)
        self.assertIn("RESULT: PASS", out)
        self.assertEqual(new[5:], lines[5:])

    def test_a_heading_in_the_same_paragraph_as_the_summary(self):
        lines = self.cv(LONG)
        for what, first, rest in (("one paragraph", [(LONG, "\n", "\n", "Key Skills")], ["New summary.\n\nKey Skills"]),
                                  ("one run", [LONG + "\n\nKey Skills"], ["New summary.\n\nKey Skills"]),
                                  ("summary in two runs", [(LONG[:90], LONG[90:], "\n", "\nKey Skills")], ["New summary.\n\nKey Skills"]),
                                  ("three paragraphs", [LONG, LONG + " Two.", (LONG + " Three.", "\n", "\n", "Key Skills")], ["New summary.", "", "\n\nKey Skills"]),
                                  ("two long lines", [LONG + "\n" + LONG + "\nOther heading"], ["New summary.\nOther heading"])):
            shutil.rmtree(self.dir / "cvs", ignore_errors=True)
            code, out, _, new = self.build("Jane Doe", [*lines[:4], *first, "Wound care, " * 20, *lines[7:]], summary="New summary.")
            self.assertEqual((code, new[4:]), (0, [*rest, "Wound care, " * 20, *lines[7:]]), what + out)

    def test_an_invented_number_fails(self):
        code, out, _, _ = self.build("Jane Doe", self.cv(LONG), summary="Nurse with 12 years on wards.")
        self.assertNotEqual(code, 0)
        self.assertIn("number '12' is not in the base CV", out)

    def test_a_missing_heading_is_explained(self):
        code, out, _, _ = self.build("Jane Doe", ["JANE DOE", "Nurse", "Profile", LONG])
        self.assertNotEqual(code, 0)
        self.assertIn("set cv_headings in config.json", out)


if __name__ == "__main__":
    unittest.main()
