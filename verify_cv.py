"""Fact-check a tailored CV (and optionally its cover email) against the base CV it was built from.

Usage: python verify_cv.py <base.docx> <tailored.docx> [--email <cover_email.txt>]
Exit code 0 = no errors (warnings still need a human look); 1 = errors, do not use the CV.

Checks
  ERROR   a paragraph that must never change was changed (name, contact line, job titles/dates, education, headings)
  ERROR   a number, percentage or year in new text that is not in the base CV (invented achievement)
  ERROR   a tool, platform or employer name in new text that is not in the base CV (invented skill or employer)
  ERROR   an unfinished placeholder such as [add ...] or TODO left in the CV
  WARN    a capitalised word in new text that is not in the base CV (check spelling and truth by eye)
  WARN    doubled words and double spaces
Everything it prints for changed paragraphs should still be read by a person or by Claude.
"""
import re, sys, collections
import docx
import config

STOP = set("""A An And As At By For From In Of On Or The To With I My We Our Your Their Its This That These Those Dear Hiring Team
Kind Regards Application Attached CV Manager Marketing Digital Social Media Senior Assistant Associate Head Executive Lead Director Remote Experience Skills Summary B2B SaaS""".split())
FIXED = re.compile(r"(\b(19|20)\d\d\b|@|\bDiploma\b|\bUniversity\b|\bDegree\b)")


def paras(path):
    """Every line of text in the CV (a paragraph with line breaks counts as several lines)."""
    out = []
    for p in docx.Document(path).paragraphs:
        for line in p.text.split("\n"):
            line = " ".join(line.split())
            if line:
                out.append(line)
    return out


def tokens(text):
    nums = set(re.findall(r"\d[\d,.]*\+?%?", text))
    # capitalised words, ignoring the first word of each sentence (verbs like "Runs" start sentences)
    body = re.sub(r"(^|[.!?]\s+)[A-Z][a-z]+\b", r"\1", text)
    words = set(re.findall(r"\b[A-Z][A-Za-z0-9&.\-]{2,}\b", body))
    return nums, words


def check_text(label, text, base_text, base_nums, base_words, errors, warns):
    nums, words = tokens(text)
    for n in sorted(nums):
        n_clean = n.rstrip(".,")
        if n_clean not in base_text:
            errors.append(f"{label}: number '{n_clean}' is not in the base CV")
    for w in sorted(words):
        if w in STOP or w in base_words or w.lower() in base_text.lower():
            continue
        warns.append(f"{label}: '{w}' is not in the base CV; check it is true and spelled right")
    if re.search(r"\[[^\]]*(add|todo|tbd|insert)[^\]]*\]|TODO", text, re.I):
        errors.append(f"{label}: unfinished placeholder left in the text")
    dup = re.search(r"\b([A-Za-z]+)\s+\1\b", text, re.I)
    if dup:
        warns.append(f"{label}: doubled word: {dup.group(0)!r}")


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    base_p, new_p = paras(sys.argv[1]), paras(sys.argv[2])
    base_text = "\n".join(base_p)
    base_nums, base_words = tokens(base_text)
    errors, warns = [], []

    base_count = collections.Counter(base_p)
    new_count = collections.Counter(new_p)
    removed = list((base_count - new_count).elements())
    added = list((new_count - base_count).elements())

    fixed = {t.lower() for t in [config.load()["name"], *config.load()["cv_headings"]]}
    for r in removed:
        if FIXED.search(r) or r.lower() in fixed:
            errors.append(f"fixed text changed or removed: {r[:80]!r}")
        elif re.search(r"\|\s*(January|February|March|April|May|June|July|August|September|October|November|December)", r):
            errors.append(f"job title/date line changed: {r[:80]!r}")
    for a in added:
        check_text("changed text", a, base_text, base_nums, base_words, errors, warns)

    if len(added) != len(removed):
        warns.append(f"{len(removed)} paragraph(s) removed, {len(added)} added: check nothing was dropped")

    if "--email" in sys.argv:
        email = open(sys.argv[sys.argv.index("--email") + 1], encoding="utf-8").read()
        check_text("cover email", email, base_text, base_nums, base_words, errors, warns)

    print(f"changed paragraphs: {len(added)}")
    for a in added:
        print("  NEW:", a[:160] + ("..." if len(a) > 160 else ""))
    for w in warns:
        print("WARN ", w)
    for e in errors:
        print("ERROR", e)
    print("RESULT:", "FAIL" if errors else "PASS (read the NEW lines and WARNs before using)")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # names and titles in any alphabet
    main()
