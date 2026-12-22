"""Where everything is, and the settings the interface shares with the bot (config.json in the folder above)."""
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent
REAL = HERE / "real"  # your local copy: private, git-ignored
CVS = REPO / "cvs"  # where build_cv.py puts tailored CVs

sys.path.append(str(REPO))
import config  # noqa: E402  (the bot's own settings loader)


def base_cvs():
    """The base CVs named under "base_cvs" in config.json. Each entry is a .docx file or a folder of them."""
    found = []
    for entry in config.load().get("base_cvs", []):
        path = (REPO / entry).resolve()  # a full path stays as it is
        found += sorted(path.glob("*.docx")) if path.is_dir() else [path] if path.suffix.lower() == ".docx" and path.is_file() else []
    return [p for p in dict.fromkeys(found) if not p.name.startswith("~$")]
