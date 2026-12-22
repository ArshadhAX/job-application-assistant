"""Read cell values from an .xlsx file using only the standard library. Nothing is ever written back."""
import re
import zipfile
import xml.etree.ElementTree as ET

M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def _text(node):
    # rich text is split into runs; phonetic hints (rPh) are not part of the value
    return "".join(t.text or "" for child in node if child.tag != M + "rPh"
                   for t in ([child] if child.tag == M + "t" else child.iter(M + "t")))


def _column(ref):
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def read(path):
    """Return {tab name: [[value, ...], ...]}. Values are str, or float for numeric cells. Row 1 is always index 0."""
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        shared = []
        if "xl/sharedStrings.xml" in names:
            shared = [_text(si) for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(M + "si")]
        rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
        book = {}
        for sheet in ET.fromstring(z.read("xl/workbook.xml")).iter(M + "sheet"):
            target = rels[sheet.get(REL)].lstrip("/")
            target = target if target.startswith("xl/") else "xl/" + target
            rows = []
            for row in ET.fromstring(z.read(target)).iter(M + "row"):
                index = int(row.get("r", len(rows) + 1)) - 1
                cells = {}
                for c in row.iter(M + "c"):
                    kind, v = c.get("t"), c.find(M + "v")
                    if kind == "inlineStr":
                        value = _text(c.find(M + "is"))
                    elif v is None or v.text is None:
                        continue
                    elif kind == "s":
                        value = shared[int(v.text)]
                    elif kind in ("str", "e", "b"):
                        value = v.text
                    else:
                        value = float(v.text)
                    if value != "":
                        cells[_column(c.get("r"))] = value
                if cells:
                    while len(rows) < index:
                        rows.append([])
                    rows.append([cells.get(i, "") for i in range(max(cells) + 1)])
            book[sheet.get("name")] = rows
        return book
