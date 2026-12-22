"""Settings shared by the scripts. Copy config.example.json to config.json and edit it.

config.json is private (git-ignored). Anything missing from it falls back to the defaults below.
"""
import json, pathlib

HERE = pathlib.Path(__file__).parent

DEFAULTS = {
    # Your name as it appears at the top of your CV. Used for CV file names and the fact-checker.
    "name": "Your Name",
    # The section headings of your CV, in your own language if you like. The first one must be the heading above your summary.
    "cv_headings": ["Professional Summary", "Key Skills", "Professional Experience", "Professional Experience Continued",
                    "Education", "Technical Proficiencies"],
    # Your base CVs (.docx files, or folders that hold only base CVs). The web interface compares tailored CVs with these.
    "base_cvs": [],
}


def load():
    cfg = dict(DEFAULTS)
    p = HERE / "config.json"
    if p.exists():
        cfg.update(json.loads(p.read_text(encoding="utf-8")))
    return cfg


def cv_prefix(cfg=None):
    """'Jane Q. Doe' -> 'CV_Jane_Q_Doe'. Letters of any alphabet are kept."""
    import re
    name = (cfg or load())["name"]
    return "CV_" + "_".join(re.sub(r"[^\w ]+|_", " ", name).split())
