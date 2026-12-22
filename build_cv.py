"""Make a tailored copy of a base CV by changing only the headline and Professional Summary.

Usage: python build_cv.py spec.json
spec.json: {"base": "<path to base .docx>", "date": "YYYY-MM-DD", "title": "<job title as advertised>",
            "headline": "Marketing Manager", "summary": "One paragraph, 60-110 words."}
Output: cvs/<date>/CV_<Your_Name>_<Job_Title>.docx and .pdf  (date = the day the postings were found).
If two postings that day share a title, add "title_suffix" e.g. the employer name (appended to the file name).
Formatting, experience, skills and contact details stay exactly as in the base CV.
"""
import json, re, sys, pathlib, subprocess
import docx
from docx.shared import RGBColor
import config


NAVY = RGBColor(0x1F, 0x38, 0x64)   # same navy as the name
BLUE = RGBColor(0x2E, 0x75, 0xB6)   # accent for the headline and rules
HEADINGS = [h.lower() for h in config.load()["cv_headings"]]  # the first one is the heading above the summary
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def accent(d):
    """A touch of colour that stays ATS-safe: real text, same fonts, no tables, images or text boxes.
    Section headings go navy, their rules and the headline under the name go blue."""
    for i, p in enumerate(d.paragraphs):
        t = p.text.strip().split("\n")[0]
        if t.lower() in HEADINGS:
            for r in p.runs:
                r.font.color.rgb = NAVY
            bdr = p._p.pPr.find(W + "pBdr") if p._p.pPr is not None else None
            if bdr is not None:
                for edge in bdr:
                    edge.set(W + "color", "2E75B6")
        elif i == 1 and p.runs:
            p.runs[0].font.color.rgb = BLUE


CVS_DIR = pathlib.Path(__file__).with_name("cvs")


def safe_title(title):
    """'Assistant Manager - Digital Marketing (1)' -> 'Assistant_Manager_Digital_Marketing'"""
    t = re.sub(r"\(\d+\)\s*$", "", title).replace("&", " and ")
    t = re.sub(r"[^\w ]+|_", " ", t)   # drop hyphens, slashes, punctuation; letters of any alphabet stay
    return "_".join(t.split())


def to_pdf(docx_path):
    ps1 = pathlib.Path(__file__).with_name("docx_to_pdf.ps1")
    subprocess.run(["powershell", "-NoProfile", "-File", str(ps1), str(docx_path)], check=True, capture_output=True)


def set_text(p, text):
    """Replace the whole paragraph, keeping the look of its first words."""
    p.runs[0].text = text
    for r in p.runs[1:]:
        r.text = ""


def set_summary(p, text):
    """Replace the summary lines of a paragraph. Word often keeps the next heading in the same paragraph, after a line break:
    from the first short line on, everything stays as it was. Returns True if the summary ended here."""
    lines, at, end = "".join(r.text for r in p.runs).split("\n"), 0, None
    ended = False
    for line in lines:
        if line.strip():
            if end is not None and len(line) <= 150:
                ended = True
                break
            end = at + len(line)
        at += len(line) + 1
    at = 0
    for i, r in enumerate(p.runs):
        old = r.text
        if i == 0 or at < end:  # runs after the summary are not touched, so their look and breaks stay
            r.text = (text if i == 0 else "") + old[max(0, end - at):]
        at += len(old)
    return ended


def main(spec_path):
    sys.stdout.reconfigure(encoding="utf-8")  # names and titles in any alphabet
    if spec_path == "--accent":  # re-colour existing tailored CVs: build_cv.py --accent a.docx b.docx
        for f in sys.argv[2:]:
            d = docx.Document(f)
            accent(d)
            d.save(f)
            to_pdf(f)
            print(pathlib.Path(f).with_suffix(".pdf"))
        return
    spec = json.loads(pathlib.Path(spec_path).read_text(encoding="utf-8"))
    if "out" not in spec:  # naming rule: cvs/<date of the job posts>/CV_<Your_Name>_<Job_Title>.docx
        spec["out"] = str(CVS_DIR / spec["date"] / f"{config.cv_prefix()}_{safe_title(spec['title'] + ' ' + spec.get('title_suffix', ''))}.docx")
    d = docx.Document(spec["base"])
    paras = d.paragraphs
    # headline sits in the first run of paragraph 1 (the line under the name)
    paras[1].runs[0].text = spec["headline"]
    # the summary is the paragraph under the first heading in cv_headings
    start = next((i for i, p in enumerate(paras) if p.text.strip().lower() == HEADINGS[0]), None)
    if start is None:
        sys.exit(f"no heading '{config.load()['cv_headings'][0]}' in the CV: set cv_headings in config.json to the headings your CV uses")
    after = [p for p in paras[start + 1:] if p.text.strip()]
    if not after or not after[0].runs or after[0].text.strip().lower() in HEADINGS:
        sys.exit("summary paragraph not found")
    ended = set_summary(after[0], spec["summary"])
    for p in after[1:]:  # a summary may go on for more long paragraphs; the first short line ends it, whatever its heading is called
        if ended or not p.runs or len(p.text.strip().split("\n")[0]) <= 150:
            break
        ended = set_summary(p, "")
    # optional bullet rewrites: [{"old": "<start of the original bullet>", "new": "<reworded bullet>"}]
    # Use only to put the job's own wording on things the candidate really did; never to add facts.
    for edit in spec.get("bullets", []):
        hits = [p for p in d.paragraphs if p.text.strip().startswith(edit["old"].strip())]
        if len(hits) != 1:
            sys.exit(f"bullet not found or ambiguous ({len(hits)} matches): {edit['old'][:60]!r}")
        set_text(hits[0], edit["new"])
    accent(d)
    out = pathlib.Path(spec["out"])
    out.parent.mkdir(parents=True, exist_ok=True)
    d.save(out)
    # also write a PDF next to the .docx (needs Microsoft Word on this PC)
    to_pdf(out)
    print(out.with_suffix(".pdf"))
    # fact-check against the base CV before anyone uses it (see verify_cv.py)
    v = subprocess.run([sys.executable, str(pathlib.Path(__file__).with_name("verify_cv.py")), spec["base"], str(out)],
                       capture_output=True, text=True, encoding="utf-8")
    print(v.stdout, v.stderr)
    if v.returncode:
        sys.exit("CV FAILED the fact check: fix the spec and rebuild; do not use or list this CV")


if __name__ == "__main__":
    main(sys.argv[1])
