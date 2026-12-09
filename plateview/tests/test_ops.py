"""Tests of plateview without a browser: plates, the files that a plate may read, the lifetime, the page of a plate,
Export, the comments, the copy of a plate for the preview of a note, decks, and the command line. Run: python3 tests/test_ops.py
It uses its own state folder in tests/tmp and deletes it at the end. Set PLATEVIEW_KEEP_TMP=1 to keep it."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
os.environ["VIEWKIT_LINK_PREFIX"] = "0"  # the printed links keep the port of the server (serverkit.link_port)

HERE = Path(__file__).resolve().parent
TMP_ROOT = HERE / "tmp"  # git ignores it
TMP_ROOT.mkdir(exist_ok=True)
tmp = Path(tempfile.mkdtemp(prefix="ops-", dir=TMP_ROOT))
os.environ["PLATEVIEW_STATE"] = str(tmp / "state")
os.environ["PLATEVIEW_GRACE"] = "2"
os.environ["PLATEVIEW_PORT"] = "8817"  # its own server: the --stop at the end never stops the server that you use
os.environ.pop("VIEWKIT_PREVIEW", None)
os.environ.pop("CLAUDE_PID", None)  # the plates of these tests have no Claude session
sys.path.insert(0, str(HERE.parent))
import plateview as pv  # noqa: E402

PLATEVIEW = str(HERE.parent / "plateview.py")
data = tmp / "data"
shutil.copytree(HERE.parent / "examples" / "demo", data)
failures = []
env = dict(os.environ)


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    if not ok:
        failures.append(name)


def raises(fn):
    try:
        fn()
    except pv.PlateError as e:
        return str(e)
    return None


def cli(*args, stdin=None):
    return subprocess.run([sys.executable, PLATEVIEW, *args], capture_output=True, text=True, input=stdin, env=env)


try:
    # ---- a plate
    m = pv.make_plate("<title>My plate</title><p>x</p>", [str(data)], base=data)
    check("a plate has an id, its title from <title>, and its folders", pv.ID_RE.match(m["id"]) and m["title"] == "My plate"
          and m["allow"] == [str(data.resolve())] and m["owner"] is None)
    check("the plate is a folder with plate.html and meta.json", (pv.PLATES / m["id"] / "plate.html").is_file()
          and pv.read_meta(m["id"])["id"] == m["id"])
    check("a bad id is refused", "no such plate" in (raises(lambda: pv.read_meta("../x")) or ""))

    # ---- the files that a plate may read
    check("a file in an allowed folder, by a relative path", pv.plate_file(m, "runs.csv") == (data / "runs.csv").resolve())
    check("the same file by its full path", pv.plate_file(m, str(data / "runs.csv")) == (data / "runs.csv").resolve())
    (tmp / "secret.csv").write_text("a\n1\n")
    check("a file outside the allowed folders is refused", "may not read" in (raises(lambda: pv.plate_file(m, "../secret.csv")) or ""))
    (data / ".hidden.csv").write_text("a\n1\n")
    check("a hidden file is refused, also in an allowed folder", "hidden" in (raises(lambda: pv.plate_file(m, ".hidden.csv")) or ""))
    check("a missing file gives a clear error", "not found" in (raises(lambda: pv.plate_file(m, "nope.csv")) or ""))

    # ---- JSON files, as they are
    (data / "sel.json").write_text('{"a0.5": {"L-GSF": [{"rank": "best", "mse": NaN}]}}')
    j = pv.read_json(pv.plate_file(m, "sel.json"))
    check("a nested JSON file is read as it is, NaN as null", j == {"a0.5": {"L-GSF": [{"rank": "best", "mse": None}]}}, j)
    check("a CSV file is not JSON", "Not a JSON file" in (raises(lambda: pv.read_json(pv.plate_file(m, "runs.csv"))) or ""))

    # ---- the lifetime
    now = time.time()
    check("a new plate stays (it is new)", pv.state_of(m, {}) == "new")
    old = {**m, "created": now - 100}
    check("an old plate with no session and no tab can go", pv.state_of(old, {}) is None)
    check("an old plate stays while a tab asks about it", pv.state_of(old, {m["id"]: now}) == "tab")
    check("a kept plate stays", pv.state_of({**old, "kept": True}, {}) == "kept")
    pv.PREVIEW = "plateview-1"
    check("an old plate of a preview server stays (the user opens the preview later)", pv.state_of(old, {}) == "preview")
    pv.PREVIEW = ""
    me = {"pid": os.getpid(), "start": pv.proc_start(os.getpid())}
    check("a plate stays while its Claude session runs", pv.state_of({**old, "owner": me}, {}) == "session")
    check("a process with the same number but another start time is not the session",
          pv.state_of({**old, "owner": {**me, "start": "Mon Jan  1 00:00:00 2001"}}, {}) is None)
    sleeper = subprocess.Popen(["sleep", "30"])
    owner = {"pid": sleeper.pid, "start": pv.proc_start(sleeper.pid)}
    alive = pv.owner_alive(owner)
    sleeper.kill(); sleeper.wait()
    check("when the session ends, it does not count", alive and not pv.owner_alive(owner))
    m2 = pv.make_plate("<p>old</p>", [str(data)], base=data)
    meta2 = pv.read_meta(m2["id"]); meta2["created"] = now - 100; pv.write_meta(m2["id"], meta2)
    gone = pv.reap({})
    check("the reaper deletes the plates that can go, and keeps the others", gone == [m2["id"]]
          and not (pv.PLATES / m2["id"]).exists() and (pv.PLATES / m["id"]).exists(), gone)

    # ---- the page of a plate
    head = pv.plate_head()
    check("the head of a plate holds the fonts, the styles, the components and pv", "@font-face" in head
          and "font/woff2;base64," in head and ".pv-table" in head and "const PV =" in head and "window.pv =" in head)
    check("the head has no </script> inside its scripts", head.count("</script>") == 1)
    out = pv.compose("<!doctype html><html><head><title>T</title></head><body>B</body></html>", "<!--HEAD-->")
    check("the head goes right after <head>", "<head><!--HEAD--><title>T</title>" in out)
    check("a fragment becomes a whole page", pv.compose("<p>B</p>", "<!--H-->").startswith("<!doctype html><html><head><!--H--></head><body><p>B</p>"))
    check("a <header> of the plate is not its <head> (the kit goes into the head, not into the header)",
          pv.compose("<title>T</title><div class=wrap><header><h1>A</h1></header></div>", "<!--H-->").startswith("<!doctype html><html><head><!--H--></head><body>"))

    # ---- Export
    m3 = pv.make_plate((data / "demo.html").read_text(), [str(data)], base=data)
    meta3 = pv.read_meta(m3["id"])
    meta3["used"] = ["runs.csv", "fig/gradnorm_e10.pdf", "../secret.csv", "json:sel.json"]
    pv.write_meta(m3["id"], meta3)
    html, _ = pv.export_plate(m3["id"])
    check("an export holds the data that the plate used", '"runs.csv": {"columns": ["optimizer"' in html, html[:200])
    check("an export holds the images, a PDF figure as a PNG", '"fig/gradnorm_e10.pdf": {"type": "image/png", "b64": "iVBOR' in html)
    check("an export never holds a file that the plate may not read", "secret.csv\": {" not in html)
    check("an export holds the JSON files as they are", '"json": {"sel.json": {"json": {"a0.5"' in html)
    check("an export has a CSP with no network", 'http-equiv="Content-Security-Policy"' in html and "connect-src" not in
          html.split('http-equiv="Content-Security-Policy" content="')[1].split('"')[0])
    check("an export does not open the print dialog", "print()" not in html)
    phtml, _ = pv.export_plate(m3["id"], printing=True)
    check("the print view is the export with the print script", "print()" in phtml and '"runs.csv": {"columns"' in phtml)
    check("the print view is a sandbox with no network that may open the print dialog",
          "sandbox allow-scripts allow-modals;" in pv.CSP_PRINT and "connect-src" not in pv.CSP_PRINT
          and "allow-same-origin" not in pv.CSP_PRINT and "allow-popups" not in pv.CSP_PRINT
          and "frame-ancestors 'none'" in pv.CSP_PRINT)

    # ---- the command line
    r = cli("new", str(data / "demo.html"), "--no-open")
    pid = r.stdout.split()[2] if r.returncode == 0 else ""
    check("plateview new makes a plate and prints its link", r.returncode == 0 and "/p/" + pid in r.stdout, r.stderr)
    meta = pv.read_meta(pid) if pid else {}
    check("by default the plate may read the folder of its file", meta.get("allow") == [str(data.resolve())], meta.get("allow"))
    r = cli("new", "-", "--allow", str(data), "--title", "From stdin", "--no-open", stdin="<p>hi</p>")
    check("plateview new - reads the HTML from stdin", r.returncode == 0 and "From stdin" in r.stdout, r.stderr)
    (tmp / "v2.html").write_text("<title>Second version</title><p>2</p>")
    r = cli("update", pid, str(tmp / "v2.html"))
    check("plateview update changes the HTML and the title", r.returncode == 0 and pv.read_meta(pid)["title"] == "Second version"
          and "2</p>" in (pv.PLATES / pid / "plate.html").read_text(), r.stderr)
    r = cli("list")
    check("plateview list shows the plates", r.returncode == 0 and pid in r.stdout and "Second version" in r.stdout, r.stdout)
    r = cli("keep", pid)
    check("plateview keep", r.returncode == 0 and pv.read_meta(pid)["kept"] is True)

    # ---- the comments
    t1 = pv.change(pid, {"op": "add", "anchor": {"quote": "Second", "prefix": "x" * 90, "suffix": " version"}, "text": "Why?"})[0]
    th = pv.read_comments(pid)[0]["threads"][0]
    check("a comment on words keeps the words and 40 characters around them", t1 == 1 and th["anchor"] ==
          {"quote": "Second", "prefix": "x" * 40, "suffix": " version"}, th)
    check("an empty comment is refused", "Write a comment" in (raises(lambda: pv.change(pid, {"op": "add", "text": " "})) or ""))
    check("a cell comment needs a column", "column" in (raises(lambda: pv.change(pid, {"op": "add", "anchor": {"table": "t"},
                                                                                    "text": "x"})) or ""))
    old_v = pv.read_comments(pid)[1]
    pv.change(pid, {"op": "add", "text": "General."})
    check("a change from an old version is refused", "changed" in (raises(lambda: pv.change(pid, {"op": "add", "text": "y"},
                                                                                          version=old_v)) or ""))
    r = cli("reply", pid, "1", "-", stdin="Because $x$.")
    r2 = cli("add", str(pv.PLATES / pid / "plate.html"), "-", "--cell", "runs.csv", "AdamW", "acc", stdin="Cell note.")
    js = json.loads(cli("comments", pid, "--json").stdout or "[]")
    check("plateview reply and plateview add write as Claude (by id, or by the path of the plate)",
          r.returncode == 0 and r2.returncode == 0 and js[0]["status"] == "answered" and js[0]["msgs"][1]["text"] == "Because $x$."
          and js[2]["anchor"] == {"table": "runs.csv", "row": "AdamW", "col": "acc"} and js[2]["msgs"][0]["author"] == "claude", js)
    r = cli("comments", pid)
    check("plateview comments prints the threads", '#1  "Second"  [answered]' in r.stdout and "#2  general  [open]" in r.stdout
          and "cell runs.csv [AdamW, acc]" in r.stdout, r.stdout)
    r = cli("show", pid)
    check("plateview show prints the HTML file and the folders", f"html: {pv.PLATES / pid / 'plate.html'}" in r.stdout
          and f"allow: {data.resolve()}" in r.stdout, r.stdout)
    check("an edit and a delete of a message", pv.change(pid, {"op": "edit", "thread": 2, "msg": 0, "text": "Edited."})[0] == 2
          and pv.change(pid, {"op": "delete", "thread": 2, "msg": 0})[0] == 2 and len(pv.read_comments(pid)[0]["threads"]) == 2)

    # ---- the copy of a plate for the preview of a note (improvekit): its folders and its comments go with it
    snap = pv.note_snapshot(pid)
    info = json.loads(Path(str(snap) + ".plate.json").read_text())
    check("a note keeps a copy of the plate, its folders and its comments", snap.is_file() and info["allow"] == [str(data.resolve())]
          and len(info["threads"]) == 2)
    penv = dict(env, VIEWKIT_PREVIEW="plateview:5", PLATEVIEW_PORT="8818")
    penv.pop("PLATEVIEW_STATE")
    penv["HOME"] = str(tmp / "home")  # the preview state folder is ~/.cache/plateview/preview/plateview-5
    r = subprocess.run([sys.executable, PLATEVIEW, "new", str(snap), str(data / "demo.html"), "--no-open"],
                       capture_output=True, text=True, env=penv)
    ids = [x.split()[2] for x in r.stdout.splitlines() if x.startswith("plateview: plate ")]
    pstate = tmp / "home" / ".cache" / "plateview" / "preview" / "plateview-5" / "plates"
    pm = json.loads((pstate / ids[0] / "meta.json").read_text()) if len(ids) == 2 else {}
    check("a preview server keeps its plates in its own folder, and new takes more than one file",
          len(ids) == 2 and all((pstate / i / "plate.html").is_file() for i in ids), r.stderr)
    check("a preview plate from the copy may read the folders of the plate, and has its comments",
          pm.get("allow") == [str(data.resolve())] and pm.get("base") == str(data.resolve())
          and len(json.loads((pstate / ids[0] / "comments.json").read_text())["threads"]) == 2, pm)
    subprocess.run([sys.executable, PLATEVIEW, "--stop"], capture_output=True, env=penv)
    r = cli("new", str(snap), "--no-open")
    nid = r.stdout.split()[2] if r.returncode == 0 else ""
    check("outside a preview, the copy of a plate gets no folders of its own", nid and pv.read_meta(nid)["allow"] ==
          [str(snap.parent.resolve())] and not (pv.PLATES / nid / "comments.json").exists(), r.stderr)
    out = tmp / "out.html"
    r = cli("export", pid, str(out))
    check("plateview export writes one file", r.returncode == 0 and out.is_file() and "window.__PV_BUNDLE" in out.read_text(), r.stderr)
    r = cli("delete", pid)
    check("plateview delete", r.returncode == 0 and not (pv.PLATES / pid).exists())
    r = cli("delete", "abcdefabcdef")
    check("a missing plate gives a clear error", r.returncode != 0 and "There is no plate" in r.stderr, r.stderr)
    r = subprocess.run([sys.executable, PLATEVIEW, str(data / "demo.html"), "--no-open"], capture_output=True, text=True, env=env)
    check("plateview FILE.html is plateview new FILE.html", r.returncode == 0 and "plateview: plate " in r.stdout, r.stderr)

    # ---- Decks: a deck folder (deck.json, a stylesheet, slides/) becomes one plate, which follows the folder
    deck = tmp / "deckdir" / "project"  # the layout of a claude.ai deck: the files in project/
    (deck / "slides").mkdir(parents=True)
    (deck / "fonts").mkdir()
    (deck / "fonts" / "Face.woff2").write_bytes(b"wOF2-test")
    (deck / "deck.json").write_text(json.dumps({"title": "A deck", "order": ["b", "a", "gone"],
        "sections": {"s1": {"description": "Part one", "start": "b"}}, "format": {"shared": ["project/deck.css"]},
        "faces": {"f": {"family": "Face", "src": "fonts/Face.woff2"}, "g": {"family": "Web", "href": "https://x/y"}}}))
    (deck / "deck.css").write_text("section { background: #fff }")
    (deck / "slides" / "a.html").write_text('<section id="a"><h2>Slide A</h2><img src="fig/p.png" alt="p">'
                                            '<img src="data:image/png;base64,AA" alt="d"><aside>Notes of A</aside></section>')
    (deck / "slides" / "b.html").write_text('<section id="b"><h2>Slide B</h2></section>')
    check("deck_json finds deck.json in DIR and in DIR/project", pv.deck_json(deck.parent) == deck / "deck.json"
          and pv.deck_json(deck) == deck / "deck.json" and pv.deck_json(tmp) is None)
    t = pv.build_deck(deck / "deck.json")
    check("a deck is one plate: <main class=pv-deck>, the title, the slides in the order of deck.json",
          pv.is_deck(t) and pv.title_of(t) == "A deck" and t.index("Slide B") < t.index("Slide A"))
    check("a deck has its stylesheet and its local fonts, not the remote ones", "section { background: #fff }" in t
          and "font-family:'Face'" in t and "data:font/woff2;base64," in t and "https://x/y" not in t)
    check("the first slide of a section names the section", '<section data-chapter="Part one" id="b">' in t)
    check("an image of the deck folder loads through pv; a data URI stays", 'data-pv-src="fig/p.png"' in t
          and 'src="data:image/png;base64,AA"' in t)
    check("a missing slide shows as a slide with the error", "This deck has no slide slides/gone.html" in t)
    check("a plain plate is not a deck", not pv.is_deck((data / "demo.html").read_text()))
    head = pv.plate_head(deck=True)
    check("a deck gets the deck runtime and only the tokens of plate.css", "pv-deck-bar" in head and "XConnector" in head
          and "--accent" in head and ".wrap {" not in head and ".wrap {" in pv.plate_head())
    r = cli("deck", str(deck.parent), "--no-open")
    did = r.stdout.split()[2] if r.returncode == 0 else ""
    dm = pv.read_meta(did) if did else {}
    check("plateview deck makes a plate that follows the folder, and may read it",
          dm.get("deck") == str(deck / "deck.json") and dm.get("allow") == [str(deck)] and dm.get("base") == str(deck), r.stderr)
    time.sleep(0.05)
    (deck / "slides" / "a.html").write_text('<section id="a"><h2>Slide A, again</h2></section>')
    dm2 = pv.refresh_deck(did, dm)
    check("a change of a slide makes the plate again", "Slide A, again" in pv.plate_html(did).read_text()
          and dm2["deck_state"] != dm["deck_state"])
    check("no change: the plate stays as it is", pv.refresh_deck(did, dm2) is dm2)
    pv.write_meta(did, dm2)
    check("the export of a deck has the deck runtime", "pv-deck-bar" in pv.export_plate(did)[0])
    r = subprocess.run([sys.executable, PLATEVIEW, str(deck.parent), "--no-open"], capture_output=True, text=True, env=env)
    check("plateview DIR makes a plate of a deck folder", r.returncode == 0 and "plateview: deck " in r.stdout, r.stderr)
    r = cli("update", did, str(data / "demo.html"))
    check("plateview update with an HTML file: the plate no longer follows the deck", r.returncode == 0
          and "deck" not in pv.read_meta(did), r.stderr)
    r = cli("deck", str(tmp), "--no-open")
    check("plateview deck of a folder without deck.json gives a clear error", r.returncode != 0 and "not a deck folder" in r.stderr, r.stderr)
finally:
    subprocess.run([sys.executable, PLATEVIEW, "--stop"], capture_output=True, env=env)
    if os.environ.get("PLATEVIEW_KEEP_TMP"):
        print("kept", tmp)
    else:
        shutil.rmtree(tmp, ignore_errors=True)

print("\n%d failure(s)" % len(failures) if failures else "\nall passed")
sys.exit(1 if failures else 0)
