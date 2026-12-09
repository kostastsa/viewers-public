"""Browser test of pv.glossary in plateview (viewkit/glossarykit.py, viewkit/web/glossary.js): the codes of an allowed
GLOSSARY.md get an underline and a tip in the plate, also in a table that a view draws later; the rubric gets a section
"Glossary" with the terms of the plate, where a <dt> of the author wins; the list of the missing abbreviations counts the
glossary terms as defined; an export keeps the glossary. Its own server on port 8816 and its own state folder.
Needs Playwright and its Chromium. Run: uv run --with playwright python tests/glossary_browser_test.py
It deletes its temporary folder in tests/tmp at the end. Set PLATEVIEW_KEEP_TMP=1 to keep it for debugging."""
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
PLATEVIEW = str(HERE.parent / "plateview.py")
PORT = "8816"
TMP_ROOT = HERE / "tmp"
TMP_ROOT.mkdir(exist_ok=True)
tmp = Path(tempfile.mkdtemp(prefix="glossary-", dir=TMP_ROOT))
(tmp / "GLOSSARY.md").write_text("""# Glossary

| Code | Name | Definition | Source |
|---|---|---|---|
| []{#code-A1}A1 | Masked energy | One network for all marginals. | plan 3.1 |
| []{#code-T3}T3 | Score-GCM | A test from conditional scores. | plan 4 |
| []{#code-D}D1–D9 | Decisions | The decisions of the project. | DECISIONS.md |
| CI | Conditional independence | The glossary definition of CI. | standard |
| SEM | Structural equation model | A DAG with noise. | standard |
""")
(tmp / "codes.csv").write_text("code,value\nT3,1\n")
(tmp / "plate.html").write_text("""<title>Glossary test</title>
<div class="wrap">
  <header><h1>Codes</h1><p class="lede">A plate with codes.</p></header>
  <div class="view" data-view="a" data-title="First view" data-group="G">
    <section class="panel"><h2>First</h2><p id="t">The model A1 and the decision D7, with CI and SEM.</p></section>
  </div>
  <div class="view" data-view="b" data-title="Second view" data-group="G">
    <section class="panel"><h2>Second</h2><div id="tbl"></div></section>
  </div>
  <div class="view rubric" data-view="rubric" data-title="Rubric">
    <section class="panel"><h2>Rubric</h2><dl><dt>CI</dt><dd>The definition of the author.</dd></dl></section>
  </div>
</div>
<script>
pv.glossary('GLOSSARY.md');
pv.view('b', () => pv.table('#tbl', 'codes.csv'));
</script>
""")
env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE")}
env.update(PLATEVIEW_PORT=PORT, PLATEVIEW_STATE=str(tmp / "state"), VIEWKIT_AUTO_IMPROVE="0")
failures = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        failures.append(name)


def cli(*args):
    return subprocess.run([sys.executable, PLATEVIEW, *args], env=env, capture_output=True, text=True)


HL = "() => { const h = CSS.highlights.get('kit-gloss'); return h ? [...h].map(r => r.toString()).sort() : null; }"
RECT = """(word) => {
  const w = document.createTreeWalker(document.getElementById('t'), NodeFilter.SHOW_TEXT);
  for (let n; (n = w.nextNode());) {
    const i = n.nodeValue.indexOf(word);
    if (i < 0) continue;
    const r = document.createRange(); r.setStart(n, i); r.setEnd(n, i + word.length);
    const b = r.getBoundingClientRect();
    return {x: b.left + b.width / 2, y: b.top + b.height / 2};
  }
  return null;
}"""

try:
    r = cli("new", str(tmp / "plate.html"), "--allow", str(tmp), "--base", str(tmp), "--no-open")
    lines = r.stdout.strip().splitlines()
    pid, url = lines[0].split()[2], lines[-1]
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1300, "height": 900})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(url)
        pg.wait_for_selector("iframe")
        fr = None
        for _ in range(50):
            fr = next((f for f in pg.frames if f != pg.main_frame), None)
            if fr and fr.evaluate("() => !!document.getElementById('t')"):
                break
            time.sleep(0.1)
        fr.wait_for_function("() => CSS.highlights.get('kit-gloss') && CSS.highlights.get('kit-gloss').size >= 4", timeout=5000)
        words = fr.evaluate(HL)
        check("the codes and acronyms of the plate get an underline", {"A1", "D7", "CI", "SEM"} <= set(words or []), words)
        box = pg.locator("iframe").bounding_box()
        rr = fr.evaluate(RECT, "A1")
        pg.mouse.move(box["x"] + rr["x"], box["y"] + rr["y"])
        fr.wait_for_selector(".kit-gloss-tip", timeout=3000)
        tip = fr.inner_text(".kit-gloss-tip")
        check("hover on a code in the plate shows its definition", "A1 — Masked energy" in tip and "One network" in tip, tip)
        pg.mouse.move(box["x"] + 2, box["y"] + 2)
        fr.click("text=Second view")
        fr.wait_for_selector("#tbl table", timeout=5000)
        fr.wait_for_function("() => [...CSS.highlights.get('kit-gloss')].some(r => r.toString() === 'T3')", timeout=5000)
        check("a code in a table that a view draws later gets an underline", True)
        fr.click(".pv-views-nav button.rubric")
        fr.wait_for_selector(".pv-glossary dt", timeout=5000)
        time.sleep(0.4)
        dts = fr.evaluate("() => [...document.querySelectorAll('.pv-glossary dt')].map(d => d.textContent)")
        check("the rubric lists the glossary terms of the plate", {"A1", "D7", "SEM", "T3"} <= set(dts), dts)
        check("a <dt> of the author wins over the glossary (CI is not in the Glossary section)", "CI" not in dts, dts)
        dd = fr.evaluate("() => { const d = [...document.querySelectorAll('.pv-glossary dt')].find(x => x.textContent === 'D7'); return d && d.nextElementSibling.textContent; }")
        check("a family code gets the definition of its range", dd and "decisions of the project" in dd, dd)
        miss = fr.evaluate("() => (document.querySelector('.pv-rubric-missing') || {}).textContent || ''")
        check("the glossary terms count as defined in the rubric check", "SEM" not in miss and "CI" not in miss, miss)
        check("no errors in the page", not errs, errs)
        b.close()
    out = tmp / "export.html"
    r = cli("export", pid, str(out))
    text = out.read_text() if out.exists() else ""
    check("an export keeps the glossary", '"glossary"' in text and "Masked energy" in text, r.stderr[-300:])
finally:
    cli("--stop")
    if not os.environ.get("PLATEVIEW_KEEP_TMP"):
        shutil.rmtree(tmp, ignore_errors=True)

print(f"\n{len(failures)} failure(s)" if failures else "\nall ok")
sys.exit(1 if failures else 0)
