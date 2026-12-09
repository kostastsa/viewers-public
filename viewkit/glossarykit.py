"""The glossary of a project: GLOSSARY.md, and its entries for the hover tips of the viewers (web/glossary.js).

GLOSSARY.md has Markdown tables with the columns Code, Name, Definition and Source (Name and Source are optional;
"Term" is a synonym of "Code"). The first cell of a row is a code (A1, E0a, LR2, CI), with an optional anchor
`[]{#ID}` before it, or a family range such as `D1–D17` or `D1-D17`: a range defines all the codes of its prefix (D<n>).

The kit only reads and parses. Each app decides if it may read the file (mdview: `can_open`, plateview: `--allow`).
"""
import re
from pathlib import Path

NAME = "GLOSSARY.md"
ANCHOR = re.compile(r"\[\]\{#([^}\s]+)\}")
RANGE = re.compile(r"^([A-Z]+)\d+[a-z]?\s*[–-]\s*\1\d+[a-z]?$")
INLINE = re.compile(r"`([^`]*)`|\*\*([^*]+)\*\*|\[([^\]]*)\]\([^)]*\)")


def plain(text):
    """Markdown of one table cell to plain text: no backquotes, bold or link targets."""
    return INLINE.sub(lambda m: next(g for g in m.groups() if g is not None), text).replace("\\|", "|").strip()


def _cells(line):
    s = line.strip()
    if not (s.startswith("|") and s.endswith("|")):
        return None
    return [c.strip() for c in re.split(r"(?<!\\)\|", s[1:-1])]


def parse(text):
    """The entries of a glossary: [{"code", "name", "definition", "source", "anchor", "family"}].
    `family` is the prefix of a range row (all codes PREFIX<n>), else ""."""
    out, head = [], None
    for line in text.splitlines():
        cells = _cells(line)
        if cells is None:
            head = None
            continue
        if all(re.fullmatch(r":?-{3,}:?", c) for c in cells if c):
            continue
        low = [c.lower() for c in cells]
        if head is None:
            if ("code" in low or "term" in low) and "definition" in low:
                head = {k: (low.index(k) if k in low else None) for k in ("code", "term", "name", "definition", "source")}
                if head["code"] is None:
                    head["code"] = head["term"]
            continue
        raw = cells[head["code"]] if head["code"] < len(cells) else ""
        m = ANCHOR.search(raw)
        code = plain(ANCHOR.sub("", raw))
        if not code:
            continue
        get = lambda k: plain(cells[head[k]]) if head[k] is not None and head[k] < len(cells) else ""  # noqa: E731
        r = RANGE.match(code)
        out.append({"code": code, "name": get("name"), "definition": get("definition"), "source": get("source"),
                    "anchor": m.group(1) if m else "", "family": r.group(1) if r else ""})
    return out


def find(start, stop=None):
    """The nearest GLOSSARY.md: in the folder `start` or in a parent folder. The search stops after the folder with
    `.git` (the root of the repository) or at `stop` (the root of the server), whichever comes first."""
    d = Path(start).resolve()
    stop = Path(stop).resolve() if stop else None
    while True:
        f = d / NAME
        if f.is_file():
            return f
        if (d / ".git").exists() or d == stop or d.parent == d:
            return None
        if stop and stop not in d.parents:
            return None
        d = d.parent


def read(path):
    """The entries of the glossary file at `path` ([] if it cannot be read)."""
    try:
        return parse(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return []
