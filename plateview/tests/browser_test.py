"""Browser test of plateview: a plate in its sandbox, the data and images by messages, the allowed folders, live data,
update, errors, Export, Keep, the comments (words, cells, the whole plate), the chat, the Oracle, the dashboard of the
notes, Delete, and the lifetime (a short GRACE). The chat and the Oracle use viewkit/tests/fake_claude.py. It uses its own server on port 8815 and its own
state folder. Needs Playwright and its Chromium. Run: uv run --with playwright python tests/browser_test.py
It deletes its temporary folder in tests/tmp at the end. Set PLATEVIEW_KEEP_TMP=1 to keep it for debugging."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright
os.environ["VIEWKIT_LINK_PREFIX"] = "0"  # the printed links keep the port of the server (serverkit.link_port)

HERE = Path(__file__).resolve().parent
PLATEVIEW = str(HERE.parent / "plateview.py")
KIT = HERE.parent.parent / "viewkit"
PORT = "8815"
TMP_ROOT = HERE / "tmp"
TMP_ROOT.mkdir(exist_ok=True)
tmp = Path(tempfile.mkdtemp(prefix="browser-", dir=TMP_ROOT))
data = tmp / "data"
shutil.copytree(HERE.parent / "examples" / "demo", data)
(tmp / "secret.csv").write_text("a,b\n1,2\n")
bindir = tmp / "bin"  # a stand-in `claude` for the chat and the Oracle
bindir.mkdir()
(bindir / "claude").write_text('#!/bin/sh\nexec python3 "%s" "$@"\n' % (KIT / "tests" / "fake_claude.py"))
(bindir / "claude").chmod(0o755)
env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE")}  # plates with no Claude session
env.update(PLATEVIEW_PORT=PORT, PLATEVIEW_STATE=str(tmp / "state"), PLATEVIEW_GRACE="4", PLATEVIEW_REAP="1",
           PLATEVIEW_CLAUDE=str(bindir / "claude"), VIEWKIT_GH=str(KIT / "tests" / "fake_gh.py"),
           FAKE_GH_LOG=str(tmp / "gh.jsonl"), VIEWKIT_NOTES_QUEUE=str(tmp / "notes-queue.jsonl"),
           VIEWKIT_AUTO_IMPROVE="0", VIEWKIT_IMPROVE_DIR=str(tmp / "improve"))
MOD = "Meta" if sys.platform == "darwin" else "Control"
failures = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        failures.append(name)


def cli(*args, extra_env=None, stdin=None):
    return subprocess.run([sys.executable, PLATEVIEW, *args, "--no-open"] if args and args[0] in ("new",) else
                          [sys.executable, PLATEVIEW, *args], env={**env, **(extra_env or {})}, capture_output=True,
                          text=True, input=stdin)


def new(path, *more, extra_env=None, stdin=None):
    r = cli("new", path, *more, extra_env=extra_env, stdin=stdin)
    if r.returncode != 0:
        raise SystemExit(r.stderr)
    lines = r.stdout.strip().splitlines()
    return lines[0].split()[2], lines[-1]


def plates():
    return {p["id"]: p for p in json.loads(cli("list", "--json").stdout or "[]")}


try:
    pid, url = new(str(data / "demo.html"))
    check("plateview new prints a link at plateview.localhost with the access key",
          url.startswith(f"http://plateview.localhost:{PORT}/p/{pid}?t="), url)
    BASE = f"http://plateview.localhost:{PORT}"
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": 1300, "height": 950}, accept_downloads=True)
        pg = ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(url)
        fr = pg.frame_locator("#frame")
        fr.locator(".pv-table tbody tr").first.wait_for(timeout=20000)
        fr.locator(".pv-grid tbody tr").first.wait_for(timeout=20000)
        pg.wait_for_timeout(1500)
        frame = pg.frames[1]

        # --- the plate
        check("the header shows the title and the state", "Optimizers on CIFAR-10" in pg.locator("#title").inner_text()
              and pg.locator("#state").inner_text() == "kept while a tab shows it")
        check("the plate is in a sandboxed frame", pg.locator("#frame").get_attribute("sandbox") == "allow-scripts")
        check("the plate has an opaque origin", frame.evaluate("() => self.origin") == "null")
        check("the plate has the default fonts", frame.evaluate("() => document.fonts.check('600 20px \"IBM Plex Sans Condensed\"')"))
        check("the table reads runs.csv (6 rows, mean ± sd, ★)", fr.locator(".pv-table tbody tr").count() == 6
              and "94.1 ± 0.2" in fr.locator(".pv-table tbody tr").first.inner_text() and fr.locator(".pv-table td.best").count() == 3)
        check("the grid reads vision_grid.csv", fr.locator(".pv-grid tbody tr").count() == 10)
        check("the chart has three lines", fr.locator(".pv-chart path.ln").count() == 3)
        check("the table has the howto box of its options (HTML, open)",
              fr.locator(".pv-table .pv-howto summary").text_content().strip() == "How to read this table"
              and fr.locator(".pv-table .pv-howto .howto-body p").count() == 2
              and frame.evaluate("() => document.querySelector('.pv-table .pv-howto').open"))
        check("the chart has the howto box (plain text in two paragraphs)",
              fr.locator(".pv-chart .pv-howto summary").text_content().strip() == "How to read this chart"
              and fr.locator(".pv-chart .pv-howto .howto-body p").count() == 2)
        imgs = frame.evaluate("() => [...document.querySelectorAll('.pv-figure img')].map(i => i.naturalWidth > 0 && i.src.startsWith('blob:'))")
        check("three figures as blob images, also the PDF one", imgs == [True, True, True], imgs)
        check("the stat cards come from the data", "94.1" in fr.locator(".kpis").inner_text())
        fr.locator(".pv-seg button", has_text="Without SGD").click()
        pg.wait_for_timeout(300)
        check("a control changes what the chart shows", fr.locator(".pv-chart path.ln").count() == 2)

        # --- the Aa menu: the fonts and the sizes of the titles and of the text (note #46)
        css = lambda sel, prop: frame.evaluate(f"() => getComputedStyle(document.querySelector('{sel}')).{prop}")
        h2px = float(css("h2", "fontSize").rstrip("px"))
        pg.locator("#fontBtn").click()
        segs = pg.locator("#fontMenu .seg")
        check("Aa opens the menu of the fonts (titles, title size, text, text size)", pg.locator("#fontMenu").is_visible()
              and pg.locator("#fontMenu .lab").all_inner_texts() == ["Titles", "Title size", "Text", "Text size"])
        segs.nth(0).locator("button", has_text="Serif").click()
        segs.nth(1).locator("button", has_text="A+").click()
        segs.nth(3).locator("button", has_text="A+").click()
        segs.nth(3).locator("button", has_text="A+").click()
        pg.wait_for_timeout(300)
        check("Serif changes the font of the titles, not of the text", "Iowan" in css("h1", "fontFamily")
              and "IBM Plex Sans" in css("body", "fontFamily"), css("h1", "fontFamily"))
        check("the title size A+ makes the titles 10 % larger", abs(float(css("h2", "fontSize").rstrip("px")) - h2px * 1.1) < 0.2,
              css("h2", "fontSize"))
        check("the text size A+ A+ makes the text 17 px, and the tables larger too", css("body", "fontSize") == "17px"
              and float(css(".pv-table table", "fontSize").rstrip("px")) > 15, css(".pv-table table", "fontSize"))
        check("the menu shows the sizes now", "110 %" in segs.nth(1).inner_text() and "17 px" in segs.nth(3).inner_text())
        pg.keyboard.press("Escape")
        check("Esc closes the menu", pg.locator("#fontMenu").is_hidden())
        pg.reload()
        fr.locator(".pv-table tbody tr").first.wait_for(timeout=20000)
        frame = pg.frames[1]
        check("the fonts stay after a reload (the same for all plates)", "Iowan" in css("h1", "fontFamily")
              and css("body", "fontSize") == "17px")
        pg.locator("#fontBtn").click()
        pg.locator("#fontMenu .note button", has_text="Default").click()
        pg.wait_for_timeout(300)
        check("Default gives the fonts and the sizes of plate.css", "Condensed" in css("h1", "fontFamily")
              and css("body", "fontSize") == "15px" and "15 px" in segs.nth(3).inner_text())
        pg.locator("#title").click()
        check("a click out of the menu closes it", pg.locator("#fontMenu").is_hidden())

        # --- the sandbox: no network, no server
        res = frame.evaluate("""async () => { try { await fetch('/api/plates'); return 'fetched'; } catch (e) { return 'blocked'; } }""")
        check("the plate cannot call the server", res == "blocked", res)
        res = frame.evaluate("""async () => { try { await fetch('https://example.com/'); return 'fetched'; } catch (e) { return 'blocked'; } }""")
        check("the plate cannot reach the network", res == "blocked", res)
        res = frame.evaluate("() => { try { return String(parent.document.title); } catch (e) { return 'blocked'; } }")
        check("the plate cannot read the frame around it", res == "blocked", res)
        (data / "nested.json").write_text('{"a": {"b": [1, 2, 3]}}')
        res = frame.evaluate("""() => pv.json('nested.json').then(j => j.a.b.length, e => e.message)""")
        check("pv.json reads a nested JSON file as it is", res == 3, res)
        res = frame.evaluate("""() => pv.data('../secret.csv').then(() => 'read', e => e.message)""")
        check("the plate cannot read a file outside its folders", "may not read" in res, res)

        # --- live data: a data file changes on disk
        runs = data / "runs.csv"
        runs.write_text(runs.read_text().replace("AdamW,1e-3,94.1", "AdamW,1e-3,95.5"))
        fr.locator(".pv-table tbody", has_text="95.5").wait_for(timeout=8000)
        check("the table and the stat cards follow the data file", "95.5" in fr.locator(".kpis").inner_text())

        # --- update: the HTML changes
        (tmp / "v2.html").write_text("<title>Version two</title><div class='wrap'><h1 id='h'>Two</h1><div id='t'></div></div>"
                                     "<script>pv.table('#t', 'runs.csv', {cols: 'optimizer,acc'})</script>")
        cli("update", pid, str(tmp / "v2.html"))
        fr.locator("#h", has_text="Two").wait_for(timeout=8000)
        pg.wait_for_timeout(500)
        check("plateview update shows the new HTML and title", pg.locator("#title").inner_text() == "Version two"
              and fr.locator(".pv-table tbody tr").count() == 6)

        # --- an error in a plate shows in the frame
        (tmp / "bad.html").write_text("<p>x</p><script>pv.table('#none', 'runs.csv'); undefinedFunction();</script>")
        cli("update", pid, str(tmp / "bad.html"))
        pg.wait_for_function("() => document.getElementById('err').classList.contains('on')", timeout=8000)
        check("an error of the plate shows above it", "undefinedFunction" in pg.locator("#err").inner_text()
              or "no element" in pg.locator("#err").inner_text(), pg.locator("#err").inner_text())
        cli("update", pid, str(data / "demo.html"))
        fr.locator(".pv-table tbody tr").first.wait_for(timeout=10000)
        fr.locator(".pv-figure img").first.wait_for(timeout=10000)
        pg.wait_for_timeout(1500)

        # --- Export: one file, which opens from the disk with its data
        with pg.expect_download() as dl:
            pg.locator("#exportBtn").click()
        out = tmp / "export.html"
        dl.value.save_as(out)
        check("Export downloads one HTML file named after the plate", dl.value.suggested_filename == "Optimizers on CIFAR-10.html", dl.value.suggested_filename)
        pe = ctx.new_page()
        reqs = []
        pe.on("request", lambda r: reqs.append(r.url))
        pe.goto(out.as_uri())
        pe.wait_for_selector(".pv-table tbody tr", timeout=10000)
        pe.wait_for_timeout(800)
        check("the exported file shows the data with no server", pe.locator(".pv-table tbody tr").count() == 6
              and pe.locator(".pv-grid tbody tr").count() == 10 and "95.5" in pe.locator(".kpis").inner_text())
        check("the exported file shows the figures", pe.evaluate("() => [...document.images].every(i => i.naturalWidth > 0)"))
        check("the exported file loads nothing from anywhere", all(u.startswith(("file:", "blob:", "data:")) for u in reqs),
              [u for u in reqs if not u.startswith(("file:", "blob:", "data:"))][:3])
        pe.close()

        # --- PDF: ⌘/Ctrl+P (also from inside the plate) opens the print view, which opens the print dialog
        ctx.add_init_script("window.print = () => { window.__printed = true; }")
        pg.locator("#title").click()
        with ctx.expect_page() as np:
            pg.keyboard.press("ControlOrMeta+p")
        pp = np.value
        pp.wait_for_function("() => window.__printed === true", timeout=15000)
        check("⌘/Ctrl+P opens the print view of the plate, and it opens the print dialog",
              pp.url.startswith(url.split("?")[0] + "/print") and pp.title() == "Optimizers on CIFAR-10"
              and pp.locator(".pv-table tbody tr").count() == 6 and pp.locator(".pv-grid tbody tr").count() == 10, pp.url)
        check("the print view shows the figures and the light theme",
              pp.evaluate("() => [...document.images].every(i => i.complete && i.naturalWidth > 0)")
              and pp.evaluate("() => document.documentElement.dataset.theme") == "light")
        check("the print view is a sandbox: no opener, no server",
              pp.evaluate("() => self.origin") == "null" and pp.evaluate("() => window.opener") is None
              and pp.evaluate("async () => { try { await fetch('/api/plates'); return 'fetched'; } catch (e) { return 'blocked'; } }") == "blocked")
        pp.close()
        frame.locator("h1").click()
        with ctx.expect_page() as np:
            pg.keyboard.press("ControlOrMeta+p")
        np.value.wait_for_function("() => window.__printed === true", timeout=15000)
        check("⌘/Ctrl+P works also when the plate has the focus", np.value.url.startswith(url.split("?")[0] + "/print"))
        np.value.close()

        # --- Keep
        pg.locator("#keepBtn").click()
        pg.wait_for_timeout(300)
        check("Keep makes the plate permanent", plates()[pid]["kept"] is True and pg.locator("#keepBtn").inner_text() == "Kept ✓")
        pg.locator("#keepBtn").click()
        pg.wait_for_timeout(300)
        check("a second click takes Keep back", plates()[pid]["kept"] is False)

        # --- comments: on selected words of the plate
        def comments():
            return json.loads(cli("comments", pid, "--json").stdout or "[]")
        title = frame.evaluate("() => document.querySelector('h1').textContent.trim()")
        frame.evaluate("""() => { const r = document.createRange(); r.selectNodeContents(document.querySelector('h1'));
                                  getSelection().removeAllRanges(); getSelection().addRange(r); }""")
        pg.locator("#cbtn").wait_for(state="visible", timeout=5000)
        check("a selection in the plate shows the comment button", "Comment" in pg.locator("#cbtn").inner_text())
        pg.locator("#cbtn").click()
        pg.locator("#pop textarea").wait_for(timeout=5000)
        check("the comment box opens on the plate, and the sidebar stays closed",
              pg.evaluate("() => document.body.classList.contains('noside')"))
        pg.locator("#pop textarea").fill("Is this the right title? $x^2$")
        pg.keyboard.press(f"{MOD}+Enter")
        pg.wait_for_timeout(600)
        cs = comments()
        check("the comment goes into the comments of the plate, with the words", len(cs) == 1 and cs[0]["anchor"]["quote"] == title, cs)
        nmarks = frame.evaluate("() => CSS.highlights.get('pv-mark').size + CSS.highlights.get('pv-active').size")
        check("the plate marks the words of the comment", nmarks == 1, nmarks)
        check("the button shows the number of comments", pg.locator("#sideBtn").inner_text() == "Comments 1")

        # --- comments: on a cell of a table
        fr.locator(".pv-table tbody td").nth(1).click()
        pg.locator("#cbtn", has_text="cell").wait_for(state="visible", timeout=5000)
        pg.locator("#cbtn").click()
        pg.locator("#pop textarea").fill("Check this number.")
        pg.locator("#pop button", has_text="Comment").click()
        pg.wait_for_timeout(800)
        cs = comments()
        check("a cell comment names the data file, the row and the column", len(cs) == 2 and cs[1]["anchor"]
              and cs[1]["anchor"].get("table") == "runs.csv" and cs[1]["anchor"].get("col"), cs[-1:])
        check("the plate marks the cell with a comment", fr.locator(".pv-table td.cmt").count() == 1)
        cell2 = fr.locator(".pv-table tbody td").nth(2)
        cell2.click()
        pg.locator("#cbtn", has_text="cell").wait_for(state="visible", timeout=5000)
        cell2.click()
        pg.locator("#cbtn").wait_for(state="hidden", timeout=5000)
        check("a second click on a cell clears the selection and the comment button (pageview#42)",
              fr.locator(".pv-table td.sel").count() == 0)

        # --- comments: about the whole plate, in the sidebar
        pg.locator("#sideBtn").click()
        pg.locator("#generalBtn").click()
        pg.locator("#threads .composer textarea").fill("A general remark.")
        pg.locator("#threads .composer button", has_text="Comment on the plate").click()
        pg.wait_for_timeout(600)
        check("a general comment shows in the sidebar", pg.locator("#threads .thread").count() == 3
              and "General comment" in pg.locator("#threads").inner_text())
        pg.locator("#threads .thread", has_text="Is this the right title").locator("q").click()
        pg.wait_for_timeout(400)
        check("a click on a comment marks its words as the active comment",
              frame.evaluate("() => CSS.highlights.get('pv-active').size") == 1)
        pg.locator("#threads .thread", has_text="A general remark").locator("button", has_text="Resolve").click()
        pg.wait_for_timeout(500)
        check("Resolve removes a comment", len(comments()) == 2)
        pg.locator("#undoBtn").click()
        pg.wait_for_timeout(500)
        check("Undo brings it back", len(comments()) == 3)
        cli("reply", pid, "1", "Yes, it is.")
        pg.locator("#threads .thread", has_text="Is this the right title").locator(".pill.answered").wait_for(timeout=6000)
        check("a reply from the command line shows in the sidebar", "Yes, it is." in pg.locator("#threads").inner_text())
        r = cli("comments", pid)
        check("plateview comments lists the threads", "#1" in r.stdout and "[answered]" in r.stdout and "#3  general" in r.stdout, r.stdout)

        # --- the keys work when the plate has the focus: the dashboard of the notes (⌘/Ctrl+Shift+.)
        fr.locator("h1").click()
        pg.keyboard.press(f"{MOD}+Shift+Period")
        pg.locator(".kitDash textarea").wait_for(timeout=5000)
        check("⌘/Ctrl+Shift+. in the plate opens the dashboard", pg.locator(".kitDash").count() == 1)
        pg.locator(".kitDash textarea").fill("The plate needs a dark grid.")
        pg.keyboard.press("Enter")
        pg.locator(".kitDashList", has_text="dark grid").wait_for(timeout=5000)
        snap = tmp / "state" / "notes" / pid / "plate.html.plate.json"
        info = json.loads(snap.read_text()) if snap.is_file() else {}
        check("a note waits in the dashboard, with a copy of the plate for its preview",
              (tmp / "state" / "notes" / pid / "plate.html").is_file() and info.get("allow") == [str(data.resolve())]
              and len(info.get("threads", [])) == 3, info)
        pg.keyboard.press("Escape")
        check("Esc closes the dashboard", pg.locator(".kitDash").count() == 0)

        # --- the chat: Claude answers, and can change the plate
        pg.locator("#chatOpen").click()
        pg.locator("#chatText").fill("Make it better EDIT")
        pg.locator("#chatSend").click()
        pg.locator(".cm.assistant", has_text="Hello from fake Claude").wait_for(timeout=15000)
        html_file = tmp / "state" / "plates" / pid / "plate.html"
        pg.wait_for_function("() => !document.querySelector('#chatSend').classList.contains('stop')", timeout=15000)
        check("the chat answers in the panel", "Done." in pg.locator("#chatMsgs").inner_text())
        check("the chat can change the HTML of the plate", "edited by fake claude" in html_file.read_text())
        log = (tmp / "state" / "plates" / pid / "chat.json")
        check("the conversation is kept with the plate", log.is_file() and "Make it better" in log.read_text())
        pg.locator("#chatMin").click()
        cli("update", pid, str(data / "demo.html"))
        fr.locator(".pv-table tbody tr").first.wait_for(timeout=10000)
        pg.wait_for_timeout(1500)

        # --- the Oracle: a background run answers the open comments
        check("the Oracle button is on while comments are open", pg.locator("#oracleBtn").is_enabled())
        pg.locator("#oracleBtn").click()
        pg.locator(".toast", has_text="answered the comments").wait_for(timeout=20000)
        cs = comments()
        check("the Oracle answers every open comment", all(t["status"] == "answered" for t in cs) and
              "fake Oracle" in pg.locator("#threads").inner_text(), [t["status"] for t in cs])
        check("the plate still marks its comments after a reload",
              frame.evaluate("() => CSS.highlights.get('pv-mark').size + CSS.highlights.get('pv-active').size") == 1
              and fr.locator(".pv-table td.cmt").count() == 1)

        # --- the lifetime: a plate stays while a tab shows it, and goes GRACE seconds after the tab closes
        pid2, url2 = new(str(data / "demo.html"))
        p2 = ctx.new_page()
        p2.goto(url2)
        p2.frame_locator("#frame").locator(".pv-table tbody tr").first.wait_for(timeout=15000)
        time.sleep(7)  # longer than GRACE: the tab keeps it
        check("a plate stays while a tab shows it", pid2 in plates())
        p2.close()
        time.sleep(7)
        check("the plate goes after the tab closes and GRACE ends", pid2 not in plates())
        # a plate stays while its Claude session runs, also with no tab
        session = subprocess.Popen(["sleep", "60"])
        pid3, _ = new(str(data / "demo.html"), extra_env={"CLAUDE_PID": str(session.pid), "CLAUDE_CODE_SESSION_ID": "test"})
        time.sleep(7)
        check("a plate stays while its Claude session runs", pid3 in plates() and plates()[pid3]["state"] == "session")
        session.kill(); session.wait()
        time.sleep(7)
        check("the plate goes after the session ends and GRACE ends", pid3 not in plates())

        # --- the list of plates, and Delete
        pg.goto(BASE + "/")
        pg.wait_for_selector("td.t a", timeout=8000)
        check("the list page shows the plates", pid in pg.locator("table").inner_text())
        pg.goto(BASE + f"/p/{pid}")
        pg.wait_for_selector("#frame", timeout=8000)
        pg.once("dialog", lambda d: d.accept())
        pg.locator("#deleteBtn").click()
        pg.wait_for_url(BASE + "/", timeout=8000)
        check("Delete removes the plate", pid not in plates())

        # --- the layout: a wide table in a panel of a row, a control that changes the table, the labels of a bar
        # chart, and the views in the sidebar
        lay = tmp / "layout"
        lay.mkdir()
        (lay / "small.csv").write_text("a,b\n1,2\n3,4\n")
        cols = [f"column_{i}" for i in range(14)]
        (lay / "big.csv").write_text(",".join(cols) + "\n" + "\n".join(",".join(f"value-{r}-{c}-long" for c in range(14)) for r in range(5)) + "\n")
        (lay / "bars.csv").write_text("name,v\n" + "\n".join(f"dataset_number_{i},{i + 1}" for i in range(30)) + "\n")
        (lay / "layout.html").write_text("""<title>Layout</title>
<div class="wrap"><header><h1>Layout</h1></header>
<div class="row2">
  <section class="panel"><h2>Toggled table <span class="tag">small.csv</span></h2><div id="seg"></div><div id="t"></div></section>
  <section class="panel"><h2>Next panel</h2><p id="next">The panel next to the table.</p></section>
</div>
<section class="panel"><h2>Bars</h2><div id="c"></div></section>
<section class="panel"><h2>Last section</h2><p style="height: 1600px">Space.</p></section>
</div>
<script>
const show = f => pv.table('#t', f, {height: 300});
pv.seg('#seg', {options: [['small.csv', 'small'], ['big.csv', 'big']], value: 'small.csv', onChange: show});
show('small.csv');
pv.chart('#c', 'bars.csv', {type: 'bar', x: 'name', y: 'v', height: 260});
</script>""")
        lid, lurl = new(str(lay / "layout.html"), "--allow", str(lay))
        pg.set_viewport_size({"width": 1500, "height": 900})
        pg.goto(lurl)
        lfr = pg.frame_locator("#frame")
        lfr.locator(".pv-table tbody tr").first.wait_for(timeout=20000)
        lfr.locator(".pv-chart text.tk").first.wait_for(state="attached", timeout=20000)  # in a hidden view
        lframe = next(f for f in pg.frames if f != pg.main_frame)
        lfr.locator(".pv-seg button", has_text="big").click()
        lfr.locator(".pv-table th", has_text="column_13").wait_for(timeout=8000)
        inside = lframe.evaluate("""() => { const p = document.querySelector('#t').closest('.panel').getBoundingClientRect(),
            t = document.querySelector('#t .pv-table').getBoundingClientRect(), n = document.querySelector('#next').closest('.panel').getBoundingClientRect();
            return t.right <= p.right + 1 && p.right <= n.left; }""")
        check("a wide table stays in its panel and scrolls, and does not go over the next panel", inside)
        (lay / "small.csv").write_text("a,b\n5,6\n")  # the old file of the box changes: it must not draw again
        pg.wait_for_timeout(2500)
        check("after a click on a control, the old file of the table does not draw over the new table",
              lfr.locator(".pv-table th", has_text="column_13").count() == 1 and lfr.locator(".pv-table tbody tr").count() == 5)
        tabs = lframe.evaluate("() => [...document.querySelectorAll('.pv-views-list button')].map(b => b.textContent)")
        check("a plate with 3 sections gets a sidebar of views; a row of panels is one view; the name has no data file",
              tabs == ["Toggled table · Next panel", "Bars", "Last section"], tabs)
        check("only the first view shows; the header stays", lfr.locator("#next").is_visible() and not lfr.locator("#c").is_visible()
              and lfr.locator("header h1").is_visible())
        check("the sidebar takes no words for a comment", lframe.evaluate("() => !!document.querySelector('.pv-views-nav').closest('.pv-ui')"))
        side = lframe.evaluate("""() => { const n = document.querySelector('.pv-views-nav').getBoundingClientRect(),
            v = document.querySelector('#next').closest('.row2').getBoundingClientRect(); return n.right <= v.left && Math.abs(n.top - v.top) < 2; }""")
        check("the sidebar is on the left of the views, at the top of the first view", side)
        lfr.locator(".pv-views-list button", has_text="Bars").click()
        pg.wait_for_timeout(800)
        check("a click in the sidebar shows its view and hides the others",
              lfr.locator("#c").is_visible() and not lfr.locator("#next").is_visible()
              and lfr.locator(".pv-views-list button[aria-selected=true]").inner_text() == "Bars")
        check("a chart of a view that was hidden draws at its full width",
              lframe.evaluate("() => document.querySelector('#c svg').viewBox.baseVal.width") > 700)
        # a horizontal label must end before the next one starts; a turned label needs 12 px (one line) to the next
        crossed = lframe.evaluate("""() => { const ts = [...document.querySelectorAll('.pv-chart text.tk:not(.lab)')]
            .filter(t => /dataset/.test(t.textContent)), n = ts.length; let bad = 0;
            for (let i = 1; i < n; i++) {
              const a = ts[i - 1].getBoundingClientRect(), b = ts[i].getBoundingClientRect();
              if (ts[i].getAttribute('transform')) { if ((a.right - a.left) && b.right - a.right < 12) bad++; }
              else if (b.left < a.right + 1) bad++;
            }
            return [n, bad]; }""")
        check("the labels of many bars turn and do not go over each other", crossed[0] > 0 and crossed[1] == 0, crossed)
        lfr.locator(".pv-views-list button[aria-selected=true]").press("ArrowDown")
        pg.wait_for_timeout(300)
        check("↓ in the sidebar opens the next view", lfr.locator(".pv-views-list button[aria-selected=true]").inner_text() == "Last section")
        lfr.locator(".pv-views-list button", has_text="Bars").click()
        (lay / "layout.html").write_text((lay / "layout.html").read_text().replace("<h1>Layout</h1>", "<h1>Layout 2</h1>"))
        cli("update", lid, str(lay / "layout.html"))
        lfr.locator("h1", has_text="Layout 2").wait_for(timeout=10000)
        pg.wait_for_timeout(800)
        check("the open view stays open when the plate loads again",
              lfr.locator(".pv-views-list button[aria-selected=true]").inner_text() == "Bars")
        lframe.evaluate("() => document.dispatchEvent(new CustomEvent('pv:reveal', {detail: document.querySelector('#next').firstChild}))")
        pg.wait_for_timeout(300)
        check("a comment in a hidden view opens its view (pv:reveal)", lfr.locator("#next").is_visible())
        lfr.locator(".pv-views-list button", has_text="Bars").click()
        pg.emulate_media(media="print")
        check("in print, all the views show and the sidebar does not",
              lfr.locator("#next").is_visible() and lfr.locator("#c").is_visible() and not lfr.locator(".pv-views-nav").is_visible())
        pg.emulate_media(media="screen")
        for name, body in (("off", '<body data-tabs="off"><h2>A</h2><p>a</p><h2>B</h2><p>b</p><h2>C</h2><p>c</p></body>'),
                           ("two", '<h2>A</h2><p>a</p><h2>B</h2><p>b</p>'),
                           ("own", '<nav class="side"></nav><div class="view" data-view="a"><h2>A</h2></div>'
                                   '<div class="view" data-view="b" hidden><h2>B</h2></div><div class="view" data-view="c" hidden><h2>C</h2></div>')):
            (lay / f"{name}.html").write_text(body)
            _, ourl = new(str(lay / f"{name}.html"), "--allow", str(lay))
            pg.goto(ourl)
            pg.wait_for_timeout(1500)
            oframe = next(f for f in pg.frames if f != pg.main_frame)
            what = {"off": "<body data-tabs=off>", "two": "a plate with 2 sections", "own": "a plate with its own sidebar script (PLATE_HOWTO.md)"}[name]
            check(f"no views for {what}",
                  oframe.evaluate("() => !document.querySelector('.pv-views-nav') && !document.querySelector('.pv-view-off')"))
        (lay / "views.html").write_text("""<title>Views</title><div class="wrap"><header><h1>Views</h1></header>
<div class="view" data-view="one" data-title="First" data-group="Group A"><div class="kpis" id="k1"><div class="kpi">ABC 1</div></div><section class="panel"><h2>One</h2><p id="p1">one XYZW</p></section></div>
<div class="view" data-view="two" data-title="Second" data-group="Group A"><section class="panel"><h2>Two</h2><div id="c2"></div></section></div>
<div class="view" data-view="three" data-title="Third" data-group="Group B"><section class="panel"><h2>Three</h2><p>three</p><a id="go" href="#one">back</a></section></div>
<div class="view rubric" data-view="rubric"><section class="panel"><h2>Rubric</h2><dl><dt>ABC</dt><dd>A term.</dd></dl></section></div>
<footer id="ft">Data: bars.csv</footer>
</div><script>pv.view('two', () => pv.chart('#c2', 'bars.csv', {type: 'bar', x: 'name', y: 'v'})); pv.view('two', () => { document.querySelector('#c2').dataset.second = '1'; });</script>""")
        _, vurl = new(str(lay / "views.html"), "--allow", str(lay))
        pg.set_viewport_size({"width": 1400, "height": 900})
        pg.goto(vurl)
        vfr = pg.frame_locator("#frame")
        vfr.locator(".pv-views-list button").first.wait_for(timeout=10000)
        pg.wait_for_timeout(800)
        vframe = next(f for f in pg.frames if f != pg.main_frame)
        items = vframe.evaluate("() => [...document.querySelectorAll('.pv-views-list > *')].map(e => (e.classList.contains('grp') ? '# ' : '') + e.textContent)")
        check("div.view gets the sidebar with its titles under the group headings, and the rubric last below a line",
              items == ["# Group A", "First", "Second", "# Group B", "Third", "", "Rubric"], items)
        check("the blocks of a view have the gap of the page column (the stat cards and the next panel)",
              vframe.evaluate("() => Math.round(document.querySelector('#p1').closest('.panel').getBoundingClientRect().top - document.querySelector('#k1').getBoundingClientRect().bottom)") == 28)
        below = vframe.evaluate("""() => { const l = document.querySelector('.pv-views-list').getBoundingClientRect(),
            f = document.querySelector('#ft').getBoundingClientRect(); return f.top >= l.bottom; }""")
        check("a short view: the footer starts below the sidebar list, which does not cover it", below)
        check("pv.view draws a view only when it first opens", vframe.evaluate("() => !document.querySelector('#c2 .pv-chart')"))
        vfr.locator(".pv-views-list button", has_text="Second").click()
        vfr.locator("#c2 .pv-chart svg").wait_for(timeout=8000)
        check("two pv.view calls for one view both draw", vframe.evaluate("() => document.querySelector('#c2').dataset.second === '1'"))
        check("… and draws it at its full width", vframe.evaluate("() => document.querySelector('#c2 svg').viewBox.baseVal.width") > 600)
        vfr.locator(".pv-views-list button", has_text="Third").click()
        vfr.locator("#go").click()
        pg.wait_for_timeout(300)
        check("a link <a href=#ID> opens view ID", vfr.locator("#p1").is_visible())
        vfr.locator(".pv-views-list button.rubric").click()
        vfr.locator(".pv-rubric-missing").wait_for(timeout=5000)
        check("the rubric lists the abbreviations of the plate that it does not define",
              vfr.locator(".pv-rubric-missing").inner_text() == "Not defined in this rubric: XYZW.", vfr.locator(".pv-rubric-missing").inner_text())
        pg.set_viewport_size({"width": 800, "height": 900})
        pg.wait_for_timeout(500)
        check("in a narrow frame the views are a row of buttons above the view",
              vframe.evaluate("() => getComputedStyle(document.querySelector('.pv-views-nav')).position === 'static'"))
        pg.set_viewport_size({"width": 1300, "height": 950})

        # --- a deck: a plate of slides from a deck folder, which follows the folder
        shutil.copytree(HERE.parent / "examples" / "deck", tmp / "deck")
        shutil.copytree(HERE.parent / "examples" / "demo", tmp / "demo")
        r = cli("deck", str(tmp / "deck"), "--allow", str(tmp / "demo"), "--no-open")
        check("plateview deck makes a plate of a deck folder", r.returncode == 0 and "deck" in r.stdout, r.stderr)
        did, durl = r.stdout.split()[2], r.stdout.strip().splitlines()[-1]
        pg.set_viewport_size({"width": 1300, "height": 900})
        pg.goto(durl)
        dfr = pg.frame_locator("#frame")
        dfr.locator(".pv-deck-bar").wait_for(timeout=15000)
        n = lambda: dfr.locator(".pv-deck-bar .n").inner_text()

        def at(k):  # wait until the deck shows slide k (a key goes to the frame and back: wait for its effect)
            try:
                dfr.locator(".pv-deck-bar .n", has_text=f"{k} / 5").wait_for(timeout=5000)
            except Exception:
                pass
            return n() == f"{k} / 5"
        check("the deck shows slide 1 of 5, one slide at a time", n() == "1 / 5" and dfr.locator(".pv-slot").count() == 5
              and dfr.locator(".pv-slot:visible").count() == 1)
        check("a deck has no Aa menu (it keeps the look of its stylesheet)", pg.locator("#fontBtn").is_hidden())
        box = dfr.locator(".pv-slot.on").bounding_box()
        check("the slide is scaled to the window, at 16:9", box and box["width"] < 1300 and abs(box["width"] / box["height"] - 16 / 9) < 0.02, box)
        dfr.locator("body").press("ArrowRight")
        check("→ in the plate shows the next slide", at(2), n())
        check("x-connector draws its lines and arrow heads", dfr.locator(".pv-slot.on x-connector svg line").count() == 4
              and dfr.locator(".pv-slot.on x-connector svg polygon").count() == 4)
        pg.locator("#title").click()
        pg.keyboard.press("ArrowRight")
        check("→ in the frame also moves the deck", at(3), n())
        dfr.locator(".pv-slot.on .stat").first.wait_for(timeout=8000)
        check("a slide reads its numbers live from the data", "94.1" in dfr.locator(".pv-slot.on #stats").inner_text())
        dfr.locator("body").press("n")
        dfr.locator(".pv-deck-notes").wait_for(state="visible", timeout=5000)
        check("N shows the speaker notes of the slide", dfr.locator(".pv-deck-notes").is_visible()
              and "pv.watch" in dfr.locator(".pv-deck-notes aside.on").inner_text())
        dfr.locator("body").press("g")
        dfr.locator("main.pv-deck[data-mode=grid]").wait_for(timeout=5000)
        check("G shows all slides in a grid", dfr.locator("main.pv-deck[data-mode=grid]").count() == 1
              and dfr.locator(".pv-slot:visible").count() == 5)
        dfr.locator(".pv-slot").nth(3).click()
        dfr.locator(".pv-slot.on .pv-chart path.ln").first.wait_for(timeout=8000)
        check("a click in the grid opens that slide", at(4) and dfr.locator("main.pv-deck[data-mode=slides]").count() == 1)
        check("a chart on a slide draws its lines", dfr.locator(".pv-slot.on .pv-chart path.ln").count() == 3)
        sl = tmp / "deck" / "slides" / "curves.html"
        sl.write_text(sl.read_text().replace("Accuracy during training", "Accuracy while it trains"))
        dfr.locator(".pv-slot.on h2", has_text="Accuracy while it trains").wait_for(timeout=10000)
        check("a change of a slide file shows at once, on the same slide, with the notes open",
              n() == "4 / 5" and dfr.locator(".pv-deck-notes").is_visible())
        dfr.locator("body").press("End")
        at(5)
        ok = pg.frames[1].wait_for_function("() => { const i = document.querySelector('.pv-slot.on img'); return i && i.naturalWidth > 0 && i.src.startsWith('blob:'); }", timeout=8000)
        check("an image of the deck loads through pv", bool(ok) and n() == "5 / 5")
        cli("add", did, "A note on the diagram.", "--quote", "The set-up")
        if pg.evaluate("() => document.body.classList.contains('noside')"):
            pg.locator("#sideBtn").click()
        pg.locator("#threads .thread", has_text="A note on the diagram").locator("q").wait_for(timeout=6000)
        pg.locator("#threads .thread", has_text="A note on the diagram").locator("q").click()
        check("a click on a comment shows its slide", at(2), n())
        r = pg.request.get(f"{BASE}/api/export?p={did}")
        dout = tmp / "deck-export.html"
        dout.write_text(r.text())
        pe = ctx.new_page()
        reqs = []
        pe.on("request", lambda q: reqs.append(q.url))
        pe.goto(dout.as_uri())
        pe.wait_for_selector(".pv-deck-bar", timeout=10000)
        pe.keyboard.press("ArrowRight")
        pe.keyboard.press("ArrowRight")
        pe.wait_for_selector(".pv-deck-bar .n:text('3 / 5')", timeout=5000)
        pe.wait_for_selector(".pv-slot.on .stat", timeout=8000)
        check("the exported deck works from the disk, with its data", pe.locator(".pv-deck-bar .n").inner_text() == "3 / 5"
              and "94.1" in pe.locator(".pv-slot.on").inner_text())
        check("the exported deck loads nothing from anywhere", all(u.startswith(("file:", "blob:", "data:")) for u in reqs))
        pe.emulate_media(media="print")
        check("in print, the deck has one slide on each page, at full size",
              pe.locator(".pv-slot:visible").count() == 5 and abs(pe.locator(".pv-slot").first.bounding_box()["width"] - 1920) < 2)
        pe.close()

        # --- the rules of the server
        r = b.new_context().request.get(f"{BASE}/api/plates")
        check("a request without the access key is refused", r.status == 403, r.status)
        r = pg.request.get(f"http://127.0.0.1:{PORT}/api/plates", headers={"Host": "evil.example"})
        check("a request with another host name is refused", r.status == 403, r.status)
        pid4, _ = new(str(data / "demo.html"))
        r = pg.request.get(f"{BASE}/p/{pid4}/plate")
        csp = r.headers.get("content-security-policy", "")
        check("the plate comes with a sandbox CSP and no network", "sandbox allow-scripts" in csp and "connect-src" not in csp
              and "default-src 'none'" in csp, csp)
        errs = [e for e in errs if "undefinedFunction" not in e]  # the error that the test puts in a plate on purpose
        check("no errors in the frame", not errs, errs)
        b.close()
finally:
    subprocess.run([sys.executable, PLATEVIEW, "--stop"], env=env, capture_output=True)
    if os.environ.get("PLATEVIEW_KEEP_TMP"):
        print("kept", tmp)
    else:
        shutil.rmtree(tmp, ignore_errors=True)

print("\n%d failure(s)" % len(failures) if failures else "\nall passed")
sys.exit(1 if failures else 0)
