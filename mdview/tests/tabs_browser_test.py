"""Browser test of the tab view of mdview (kit.tabView in viewkit/web/kit.js): Tabs in the contents shows one top-level
section at a time, the text before the first heading is in the first tab (no tab of its own), the title and the
footnotes are on every tab,
a click on an entry, on Next, on a comment or on a link shows the correct tab, a reload keeps the view and the tab of
the address, a change of the file keeps the tab, ⌘/Ctrl+Shift+E turns the view off, and a lone # title is on every
tab, with an entry that is a label and not a link. Its own server on port 8837.
Needs Playwright and its Chromium, and pandoc. Run:
    uv run --with playwright python tests/tabs_browser_test.py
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
os.environ.pop("VIEWKIT_PREVIEW", None)  # the server of the test is not the preview of a proposal (no card over the page)

HERE = Path(__file__).resolve().parent
MDVIEW = str(HERE.parent / "mdview.py")
PORT = "8837"
TMP_ROOT = HERE / "tmp"
TMP_ROOT.mkdir(exist_ok=True)
tmp = Path(tempfile.mkdtemp(prefix="tabs-", dir=TMP_ROOT))
DOC = """---
title: Report
---
The intro paragraph comes before the headings.

## Alpha

The alpha text has a [link to gamma](#gamma).

### Alpha sub

The alpha sub text.

## Beta

The beta text has {==the marked words==}{>>Check this.<<} in it.

## Gamma {#gamma}

The gamma text.[^1]

[^1]: The footnote text.
"""
(tmp / "doc.md").write_text(DOC)
FILL = " ".join(["Filler words make this part long."] * 100)  # about 3300 characters
(tmp / "long.md").write_text(f"""---
title: Long
---
## Short

The short text.

## Medium

### Medium one

The medium one text.

### Medium two

The medium two text.

## Big

The big intro.

### Part one

The part one text. {FILL}

### Part two

The part two text. {FILL}

#### Two A

The two a text. {FILL}

#### Two B

The two b text. {FILL}

### Part three

The part three text has {{==the far words==}}{{>>Far comment.<<}} in it. {FILL}

## End

The end text.
""")
(tmp / "tops.md").write_text(f"# First\n\nThe first intro.\n\n## Sub one\n\nThe sub one text. {FILL} {FILL}\n\n"
                             f"## Sub two\n\nThe sub two text. {FILL} {FILL}\n\n# Second\n\nThe second text.\n")
(tmp / "lone.md").write_text("# The lone title\n\nThe lone intro.\n\n## One\n\nThe one text.\n\n## Two\n\nThe two text.\n")
env = dict(os.environ, MDVIEW_PORT=PORT, VIEWKIT_ART=str(tmp / "no-art"))


def open_url(path):
    return subprocess.run([sys.executable, MDVIEW, str(path), "--no-open"], env=env, capture_output=True, text=True,
                          check=True).stdout.strip().split()[-1]


failures = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        failures.append(name)


# The words of the shown blocks of the document (mdview puts each word in a span, ERRORS.md E7)
SHOWN = """() => [...document.getElementById('doc').children].filter(e => e.offsetParent !== null && e.id !== 'tabPager')
  .map(e => e.textContent.replace(/\\s+/g, ' ').trim()).join(' | ')"""
TABON = "() => [...document.querySelectorAll('#tocList a.tabon .t')].map(a => a.textContent.trim())"


def toc(pg, text):
    pg.locator("#tocList a", has_text=text).first.click()
    time.sleep(0.2)


try:
    url = open_url(tmp / "doc.md")
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1300, "height": 900})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(url)
        pg.wait_for_selector("#doc h2")
        check("the normal view shows all the sections", "Gamma" in pg.evaluate(SHOWN) and "intro" in pg.evaluate(SHOWN))
        check("Tabs shows in the contents", pg.is_visible("#tabsBtn"))
        check("the pager is hidden in the normal view", not pg.is_visible("#tabPager"))

        pg.click("#tabsBtn")
        time.sleep(0.2)
        shown = pg.evaluate(SHOWN)
        check("Tabs shows the first tab only: the text before the headings goes into the first section",
              "intro paragraph" in shown and "alpha text" in shown and "beta" not in shown, shown)
        check("the title and the footnotes are on every tab", shown.startswith("Report") and "footnote text" in shown, shown)
        check("no entry Start: the first section is the shown tab", pg.evaluate(TABON) == ["Alpha", "Alpha sub"]
              and pg.locator("#tocList a.start").count() == 0, pg.evaluate(TABON))
        check("Tabs is pressed", pg.get_attribute("#tabsBtn", "aria-pressed") == "true")
        check("the pager has Next only", pg.inner_text("#tabPager").strip() == "Beta →", pg.inner_text("#tabPager"))

        toc(pg, "Beta")
        shown = pg.evaluate(SHOWN)
        check("a click on an entry shows its tab", "beta text" in shown and "alpha" not in shown and "intro" not in shown,
              shown)
        check("the entry of the shown tab gets a background", pg.evaluate(TABON) == ["Beta"], pg.evaluate(TABON))
        pager = pg.inner_text("#tabPager")
        check("the pager has the previous and the next tab", "← Alpha" in pager and "Gamma →" in pager, pager)

        pg.click("#tabPager .next")
        time.sleep(0.2)
        shown = pg.evaluate(SHOWN)
        check("Next shows the next tab", "gamma text" in shown and "beta" not in shown, shown)
        check("a change of tab goes to the top of the page", pg.evaluate("scrollY") == 0, pg.evaluate("scrollY"))

        pg.locator(".thread .top").first.click()
        time.sleep(0.4)
        check("a click on a comment shows the tab of its words", "beta text" in pg.evaluate(SHOWN), pg.evaluate(SHOWN))

        toc(pg, "Alpha sub")
        shown = pg.evaluate(SHOWN)
        check("an entry of a subsection shows the tab of its section",
              "alpha text" in shown and "alpha sub text" in shown and "beta" not in shown, shown)
        check("the entries of the tab and its subsection get a background", pg.evaluate(TABON) == ["Alpha", "Alpha sub"],
              pg.evaluate(TABON))

        pg.click("#doc a[href='#gamma']")
        time.sleep(0.3)
        check("a link to a heading shows its tab", "gamma text" in pg.evaluate(SHOWN), pg.evaluate(SHOWN))

        toc(pg, "Beta")
        pg.reload()
        pg.wait_for_selector("#doc h2", state="attached")
        time.sleep(0.4)
        shown = pg.evaluate(SHOWN)
        check("a reload keeps the tab view and the tab of the address", "beta text" in shown and "gamma" not in shown,
              shown)

        (tmp / "doc.md").write_text(DOC.replace("The beta text", "The new beta text"))
        pg.wait_for_function("() => document.getElementById('doc').textContent.includes('new beta')", timeout=8000)
        time.sleep(0.3)
        shown = pg.evaluate(SHOWN)
        check("a change of the file keeps the tab", "new beta text" in shown and "gamma" not in shown, shown)

        pg.keyboard.press("ControlOrMeta+Shift+E")
        time.sleep(0.2)
        shown = pg.evaluate(SHOWN)
        check("⌘/Ctrl+Shift+E turns the tab view off", "intro" in shown and "gamma text" in shown, shown)
        check("no block stays hidden", pg.evaluate("document.querySelectorAll('.kit-tabaway').length") == 0)
        check("the pager goes", not pg.is_visible("#tabPager"))

        pg.goto(open_url(tmp / "lone.md"))
        pg.wait_for_selector("#doc h2")
        pg.click("#tabsBtn")
        time.sleep(0.2)
        shown = pg.evaluate(SHOWN)
        check("a lone # title is not a tab: its text goes into the first section",
              "lone intro" in shown and "one text" in shown and "two text" not in shown, shown)
        toc(pg, "Two")
        shown = pg.evaluate(SHOWN)
        check("a lone # title is on every tab", shown.startswith("The lone title") and "two text" in shown
              and "lone intro" not in shown, shown)
        check("the entry of the lone title is a label", pg.evaluate(TABON) == ["Two"]
              and pg.locator("#tocList a.title").count() == 1
              and pg.eval_on_selector("#tocList a.title", "a => getComputedStyle(a).cursor") == "default")
        toc(pg, "The lone title")
        shown = pg.evaluate(SHOWN)
        check("a click on the entry of the lone title does not change the tab", "two text" in shown
              and "one text" not in shown, shown)

        # --- sub-tabs: a very long ## tab with ### headings shows one ### part at a time, under its ## heading
        pg.goto(open_url(tmp / "long.md"))
        pg.wait_for_selector("#doc h2")
        if pg.get_attribute("#tabsBtn", "aria-pressed") != "true":
            pg.click("#tabsBtn")
        time.sleep(0.2)
        toc(pg, "Medium two")
        shown = pg.evaluate(SHOWN)
        check("a short ## tab with ### headings stays one tab", "medium one text" in shown and "medium two text" in shown,
              shown)
        toc(pg, "Big")
        shown = pg.evaluate(SHOWN)
        check("a long ## tab: the first sub-tab has the ## text and the first ### part",
              "big intro" in shown and "part one text" in shown and "part two text" not in shown, shown[:200])
        check("the pager goes to the next ### part", pg.inner_text("#tabPager").strip().endswith("Part two →"),
              pg.inner_text("#tabPager"))
        pg.click("#tabPager .next")
        time.sleep(0.2)
        shown = pg.evaluate(SHOWN)
        check("each other sub-tab shows the ## heading on top and its own part only",
              shown.startswith("Long | Big | Part two") and "big intro" not in shown and "part one text" not in shown
              and "part three text" not in shown, shown[:200])
        check("each level: a long ### part with #### headings splits too, and its text goes into its first sub-tab",
              "part two text" in shown and "two a text" in shown and "two b text" not in shown, shown[:200])
        check("the entries of the ## heading, the ### part and the shown #### part get a background",
              pg.evaluate(TABON) == ["Big", "Part two", "Two A"], pg.evaluate(TABON))
        check("the pager has the previous part (the first sub-tab has the name of the ## heading) and the next part",
              "← Big" in pg.inner_text("#tabPager") and "Two B →" in pg.inner_text("#tabPager"),
              pg.inner_text("#tabPager"))
        pg.click("#tabPager .next")
        time.sleep(0.2)
        shown = pg.evaluate(SHOWN)
        check("a #### sub-tab shows the ## and the ### headings on top, then its own part only",
              shown.startswith("Long | Big | Part two | Two B") and "part two text" not in shown
              and "two a text" not in shown and "part three text" not in shown, shown[:200])
        check("the pager goes from the last #### part to the next ### part",
              "← Part two" in pg.inner_text("#tabPager") and "Part three →" in pg.inner_text("#tabPager"),
              pg.inner_text("#tabPager"))
        toc(pg, "Part two")
        shown = pg.evaluate(SHOWN)
        check("the entry of a split ### part shows its first sub-tab", "part two text" in shown and "two b text" not in shown,
              shown[:200])
        toc(pg, "Short")
        pg.locator(".thread .top").first.click()
        time.sleep(0.4)
        shown = pg.evaluate(SHOWN)
        check("a click on a comment shows the sub-tab of its words", "part three text" in shown
              and "part two text" not in shown, shown[:200])
        check("after the last ### part, Next goes to the next ## tab", pg.inner_text("#tabPager").strip().endswith("End →"),
              pg.inner_text("#tabPager"))
        toc(pg, "Big")
        shown = pg.evaluate(SHOWN)
        check("the entry of the ## heading shows its first sub-tab", "big intro" in shown and "part three text" not in shown,
              shown[:200])

        # --- the # level: with two # headings the tabs are the # sections, and a long one splits at its ## headings
        pg.goto(open_url(tmp / "tops.md"))
        pg.wait_for_selector("#doc h1")
        if pg.get_attribute("#tabsBtn", "aria-pressed") != "true":
            pg.click("#tabsBtn")
        time.sleep(0.2)
        toc(pg, "Sub two")
        shown = pg.evaluate(SHOWN)
        check("a long # tab splits at its ## headings, under the # heading",
              shown.startswith("First | Sub two") and "first intro" not in shown and "sub one text" not in shown
              and "second text" not in shown, shown[:200])
        check("Next goes from the last ## part to the next # tab", pg.inner_text("#tabPager").strip().endswith("Second →"),
              pg.inner_text("#tabPager"))
        check("no errors in the page", not errs, errs)
        b.close()
finally:
    subprocess.run([sys.executable, MDVIEW, "--stop"], env=env, capture_output=True)
    if os.environ.get("MDVIEW_KEEP_TMP"):
        print("kept", tmp)
    else:
        shutil.rmtree(tmp, ignore_errors=True)

print(f"\n{len(failures)} failure(s)" if failures else "\nall ok")
sys.exit(1 if failures else 0)
