"""Browser test of the glossary tips of mdview (viewkit/glossarykit.py, viewkit/web/glossary.js): the codes of a
GLOSSARY.md get a dotted underline (the CSS Highlight API) and a tip on hover, a family range (D1–D9) covers D7, a code
in a code block has no tip, a click opens the entry in GLOSSARY.md, the DOM of the document does not change, and a
document that may not open the glossary gets no tips. Its own server on port 8836.
Needs Playwright and its Chromium, and pandoc. Run:
    uv run --with playwright python tests/glossary_browser_test.py
It makes its temporary folder in tests/tmp and deletes it at the end. Set MDVIEW_KEEP_TMP=1 to keep it for debugging."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright
os.environ["VIEWKIT_LINK_PREFIX"] = "0"

HERE = Path(__file__).resolve().parent
MDVIEW = str(HERE.parent / "mdview.py")
PORT = "8836"
TMP_ROOT = HERE / "tmp"
TMP_ROOT.mkdir(exist_ok=True)
tmp = Path(tempfile.mkdtemp(prefix="glossary-", dir=TMP_ROOT))
(tmp / "GLOSSARY.md").write_text("""# Glossary

| Code | Name | Definition | Source |
|---|---|---|---|
| []{#code-A1}A1 | Masked energy | One network for all marginals. | plan 3.1 |
| []{#code-D}D1–D9 | Decisions | The decisions of the project. | DECISIONS.md |
""")
(tmp / "doc.md").write_text("""# Notes

The model A1 and the decision D7 are in the [glossary](GLOSSARY.md). A10 and DA1 are not codes.

```
A1 in a code block
```
""")
(tmp / "other").mkdir()  # a glossary that no granted document links to: mdview may not open it
(tmp / "other" / "GLOSSARY.md").write_text((tmp / "GLOSSARY.md").read_text())
(tmp / "other" / "plain.md").write_text("# Plain\n\nThe model A1 here has no tip.\n")
env = dict(os.environ, MDVIEW_PORT=PORT, VIEWKIT_ART=str(tmp / "no-art"))


def open_url(path):
    return subprocess.run([sys.executable, MDVIEW, str(path), "--no-open"], env=env, capture_output=True, text=True,
                          check=True).stdout.strip().split()[-1]


failures = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        failures.append(name)


RECT = """(word) => {  // the box of the first word `word` in the paragraphs of the document
  const w = document.createTreeWalker(document.getElementById('doc'), NodeFilter.SHOW_TEXT);
  for (let n; (n = w.nextNode());) {
    if (n.parentElement.closest('pre')) continue;
    const re = new RegExp('(^|[^A-Za-z0-9])' + word + '(?![A-Za-z0-9])'), m = re.exec(n.nodeValue);
    if (!m) continue;
    const r = document.createRange(), i = m.index + m[1].length;
    r.setStart(n, i); r.setEnd(n, i + word.length);
    const b = r.getBoundingClientRect();
    return {x: b.left + b.width / 2, y: b.top + b.height / 2};
  }
  return null;
}"""
HL = "() => { const h = CSS.highlights.get('kit-gloss'); return h ? [...h].map(r => r.toString()) : null; }"

try:
    url_doc = open_url(tmp / "doc.md")
    url_plain = open_url(tmp / "other" / "plain.md")
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1200, "height": 900})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(url_doc)
        pg.wait_for_selector("#doc p")
        pg.wait_for_function("() => CSS.highlights.get('kit-gloss')", timeout=5000)
        words = pg.evaluate(HL)
        check("the codes of the text get an underline (A1, D7)", sorted(words or []) == ["A1", "D7"], words)
        check("a code in a code block, A10 and DA1 get no underline", words is not None and "A10" not in words)
        nodes = pg.evaluate("() => document.querySelectorAll('#doc .kit-gloss, #doc abbr').length")
        check("the tips do not change the DOM of the document", nodes == 0, nodes)
        r = pg.evaluate(RECT, "A1")
        pg.mouse.move(r["x"], r["y"])
        pg.wait_for_selector(".kit-gloss-tip", timeout=3000)
        tip = pg.inner_text(".kit-gloss-tip")
        check("hover on a code shows its name and definition",
              "A1 — Masked energy" in tip and "One network for all marginals." in tip and "plan 3.1" in tip, tip)
        r = pg.evaluate(RECT, "D7")
        pg.mouse.move(r["x"], r["y"])
        time.sleep(0.3)
        tip = pg.inner_text(".kit-gloss-tip")
        check("a family range (D1–D9) gives the tip of D7", "Decisions" in tip, tip)
        pg.mouse.move(5, 5)
        time.sleep(0.3)
        check("the tip goes when the pointer leaves the code", pg.locator(".kit-gloss-tip").count() == 0)
        r = pg.evaluate(RECT, "A1")
        pg.mouse.move(r["x"], r["y"])
        time.sleep(0.2)
        pg.mouse.click(r["x"], r["y"])
        pg.wait_for_url("**/view?f=*GLOSSARY.md*", timeout=5000)
        check("a click on a code opens its entry in GLOSSARY.md", pg.url.endswith("#code-A1"), pg.url)
        time.sleep(0.5)
        check("GLOSSARY.md itself has no tips", pg.evaluate(HL) in (None, []), pg.evaluate(HL))
        pg.goto(url_plain)
        pg.wait_for_selector("#doc p")
        time.sleep(0.8)
        check("a document that may not open the glossary gets no tips", pg.evaluate(HL) in (None, []), pg.evaluate(HL))
        check("no errors in the page", not errs, errs)
        b.close()
finally:
    subprocess.run([sys.executable, MDVIEW, "--stop"], env=env, capture_output=True)
    if not os.environ.get("MDVIEW_KEEP_TMP"):
        shutil.rmtree(tmp, ignore_errors=True)

print(f"\n{len(failures)} failure(s)" if failures else "\nall ok")
sys.exit(1 if failures else 0)
