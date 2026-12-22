"""Line up a base CV with a tailored CV, and put the fact checker's output into plain words.

Pass or fail always comes from the bot's own checker, verify_cv.py, run unchanged. Everything here only reads.
"""
import collections
import contextlib
import difflib
import io
import json
import re
import subprocess
import sys

from paths import REPO, config

CHECKER = REPO / "verify_cv.py"


def sections():
    """The CV's section headings, as set in config.json."""
    try:
        settings = config.load()
    except ValueError:  # an unreadable config.json is reported elsewhere, and sample mode does not need it
        settings = config.DEFAULTS
    return {h.lower() for h in settings["cv_headings"]}


def segments(old, new, flags):
    """Two lists of [text, kind]. Kinds: same, gone (base only), new (tailored only), flag (named by the checker)."""
    a, b = old.split(), new.split()
    # A full stop or comma that moved is not a changed word, unless punctuation is the only thing that changed.
    plain = lambda words: [w.rstrip(".,;:") or w for w in words]
    x, y = (a, b) if plain(a) == plain(b) else (plain(a), plain(b))
    ops = [list(op) for op in difflib.SequenceMatcher(None, x, y, autojunk=False).get_opcodes()]
    for i, op in enumerate(ops):  # one or two matching words between two changes only make the highlight choppy
        if op[0] == "equal" and 0 < i < len(ops) - 1 and op[2] - op[1] <= 2:
            op[0] = "replace"
    sides = []
    for words, start, end, kind in ((a, 1, 2, "gone"), (b, 3, 4, "new")):
        out = []
        for op in ops:
            for word in words[op[start]:op[end]]:
                k = "same" if op[0] == "equal" else "flag" if kind == "new" and word.strip(".,;:()'\"") in flags else kind
                if out and out[-1][1] == k:
                    out[-1][0] += " " + word
                else:
                    out.append([word, k])
        sides.append(out)
    return sides


def pairs(old, new):
    """Pair replaced lines in order, choosing the pairing with the most similar lines."""
    gain = [[difflib.SequenceMatcher(None, a.split(), b.split(), autojunk=False).ratio() - 0.2 for b in new] for a in old]
    best = [[0.0] * (len(new) + 1) for _ in range(len(old) + 1)]
    for i in range(len(old) - 1, -1, -1):
        for j in range(len(new) - 1, -1, -1):
            best[i][j] = max(best[i + 1][j], best[i][j + 1], best[i + 1][j + 1] + max(gain[i][j], 0))
    i = j = 0
    while i < len(old) or j < len(new):
        if i < len(old) and j < len(new) and gain[i][j] > 0 and best[i][j] == best[i + 1][j + 1] + gain[i][j]:
            yield old[i], new[j]
            i, j = i + 1, j + 1
        elif j == len(new) or (i < len(old) and best[i][j] == best[i + 1][j]):
            yield old[i], None
            i += 1
        else:
            yield None, new[j]
            j += 1


def side_by_side(found):
    """A line taken out right next to a line put in is one swap, such as one skill for another."""
    out = []
    for old, new in found:
        if out and ((out[-1][0] is None and new is None) or (out[-1][1] is None and old is None)):
            out[-1] = (out[-1][0] or old, out[-1][1] or new)
        else:
            out.append((old, new))
    return out


def compare(base, tailored, flags=()):
    """Rows for the screen: {kind, base, new}. Kinds: section, same, changed, added, removed, moved."""
    in_base, in_new = collections.Counter(base), collections.Counter(tailored)
    rows, headings = [], sections()
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, base, tailored, autojunk=False).get_opcodes():
        if op == "equal":
            for line in base[i1:i2]:
                rows.append({"kind": "section" if line.lower() in headings else "same", "base": [[line, "same"]], "new": [[line, "same"]]})
            continue
        for old, new in side_by_side(list(pairs(base[i1:i2], tailored[j1:j2]))):
            if old and new:
                left, right = segments(old, new, flags)
                rows.append({"kind": "changed", "base": left, "new": right})
            elif old:
                moved = in_new[old] >= in_base[old]
                rows.append({"kind": "moved" if moved else "removed", "base": [[old, "same" if moved else "gone"]], "new": None})
            elif in_base[new] >= in_new[new]:
                rows.append({"kind": "moved", "base": None, "new": [[new, "same"]]})
            else:
                rows.append({"kind": "added", "base": None, "new": segments("", new, flags)[1]})
    return rows


WORDING = [  # the checker's own messages, said plainly
    (r"number '(.+?)' is not in the base CV", "The number {0} is not on your base CV."),
    (r"unfinished placeholder left in the text", "An unfinished placeholder was left in the text."),
    (r"doubled word: ['\"](.+?)['\"]", "A word is doubled: \u201c{0}\u201d."),
    (r"(\d+) paragraph\(s\) removed, (\d+) added: .*", "{0} lines were taken out and {1} put in. Check that nothing important was dropped."),
    (r"fixed text changed or removed: ['\"](.+)['\"]", "A line that must never change was changed or removed: \u201c{0}\u201d"),
    (r"job title/date line changed: ['\"](.+)['\"]", "A job title or its dates were changed: \u201c{0}\u201d"),
]


def findings(output):
    """The checker's result and its messages. A message with no plain wording is passed on exactly as printed."""
    result, found, flags, words = None, [], set(), []
    for line in output.splitlines():
        if line.startswith("RESULT:"):
            result = "fail" if "FAIL" in line else "pass" if "PASS" in line else None
        level, _, message = line.partition(" ")
        if level not in ("WARN", "ERROR"):
            continue
        message = message.strip()
        message = re.sub(r"^changed text: ", "", message)
        named = re.match(r"(?:number )?'(.+?)' is not in the base CV", message)
        if named:
            flags.add(named.group(1))
            if level == "WARN":
                words.append(f"\u201c{named.group(1)}\u201d")
                continue
        text = message
        for pattern, plain in WORDING:
            m = re.fullmatch(pattern, message)
            if m:
                text = plain.format(*m.groups())
                break
        found.append({"level": "problem" if level == "ERROR" else "warning", "text": text})
    if words:  # the checker prints one line for each word; together they read as one thing to do
        text = f"Not on your base CV: {', '.join(words)}. Check that {'it is' if len(words) == 1 else 'each one is'} true and spelled right."
        found.append({"level": "warning", "text": text})
    found.sort(key=lambda f: f["level"])  # problems first
    return {"result": result, "findings": found, "flags": flags}


def view(base_name, base, tailored, output, **extra):
    """Everything the screen shows for one CV."""
    checked = findings(output)
    return {"base_name": base_name, "result": checked["result"], "findings": checked["findings"],
            "rows": compare(base, tailored, checked["flags"]), **extra}


# ---------- real CVs ----------

def lines_of(path):
    """The lines of a Word CV, split the same way as the checker does it."""
    import docx
    return [line for p in docx.Document(path).paragraphs for line in (" ".join(x.split()) for x in p.text.split("\n")) if line]


def closest(lines, bases):
    """The bot does not record which base CV it used, so take the one sharing the most lines. None if under half match."""
    here = collections.Counter(lines)
    shared = {path: sum((here & collections.Counter(base)).values()) for path, base in bases.items()}
    best = max(shared, key=shared.get, default=None)
    return best if best and shared[best] * 2 >= len(lines) else None


def run_checker(pairs):
    """The checker's printed output for each (base, tailored) pair. One separate process does them all, to stay quick."""
    done = subprocess.run([sys.executable, "-B", __file__], input=json.dumps([[str(a), str(b)] for a, b in pairs]), text=True,
                          encoding="utf-8", capture_output=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return json.loads(done.stdout) if done.returncode == 0 else [""] * len(pairs)


def main():
    pairs = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    import verify_cv
    out = []
    for base, tailored in pairs:
        text = io.StringIO()
        sys.argv = [str(CHECKER), base, tailored]
        try:
            with contextlib.redirect_stdout(text):
                verify_cv.main()
        except SystemExit:
            pass  # how the checker always ends
        except Exception:
            text = io.StringIO()  # no result, so the screen says the check did not finish
        out.append(text.getvalue())
    print(json.dumps(out))


if __name__ == "__main__":
    main()
