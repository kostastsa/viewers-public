"""Test of the links through an SSH tunnel: serverkit.link_port, Net.link_port and cookie_name. No server, no network.
Run: python3 tests/link_test.py"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import serverkit  # noqa: E402

failures = []


def check(name, got, want):
    ok = got == want
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"  got {got!r}, want {want!r}"))
    if not ok:
        failures.append(name)


def with_env(**env):
    for k, v in env.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


with_env(VIEWKIT_LINK_PREFIX="1")
check("--no-open with the prefix 1: 1 + the port", serverkit.link_port(8767, False), 18767)
check("the browser of this computer: the port", serverkit.link_port(8767, True), 8767)
check("a network address: the port", serverkit.link_port(8767, False, local=False), 8767)
with_env(VIEWKIT_LINK_PREFIX="2")
check("--no-open on the Mac mini: 2 + the port", serverkit.link_port(8869, False), 28869)
check("a port that would be too large stays", serverkit.link_port(10000, False), 10000)
for off in ("0", "", "x", "12"):
    with_env(VIEWKIT_LINK_PREFIX=off)
    check(f"VIEWKIT_LINK_PREFIX={off!r} turns it off", serverkit.link_port(8767, False), 8767)

with tempfile.TemporaryDirectory() as home:  # the file ~/.config/viewkit/link-prefix
    with_env(VIEWKIT_LINK_PREFIX=None, HOME=home)
    check("no variable and no file: the port", serverkit.link_port(8767, False), 8767)
    (Path(home) / ".config" / "viewkit").mkdir(parents=True)
    (Path(home) / ".config" / "viewkit" / "link-prefix").write_text("1\n")
    check("the file link-prefix gives the prefix", serverkit.link_port(8767, False), 18767)
    with_env(VIEWKIT_LINK_PREFIX="0")
    check("the variable is stronger than the file", serverkit.link_port(8767, False), 8767)

    with_env(VIEWKIT_LINK_PREFIX="1", PYVIEW_BIND=None, PYVIEW_NAMES=None)
    net = serverkit.Net("pyview", "PYVIEW")
    check("Net on 127.0.0.1: the tunnel port", net.link_port(8766, False), 18766)
    with_env(PYVIEW_NAMES="mac-mini")
    check("Net with a network name: the port", net.link_port(8766, False), 8766)
    with_env(PYVIEW_NAMES=None)

check("the cookie of a tunnel tab has the port of the browser",
      serverkit.cookie_name("pdfview", "pdfview.localhost:18767", 8767), "pdfview18767")
check("the cookie of a local tab is the same as before",
      serverkit.cookie_name("pdfview", "pdfview.localhost:8767", 8767), "pdfview8767")
check("a Host header without a port: the port of the server",
      serverkit.cookie_name("pdfview", "pdfview.localhost", 8767), "pdfview8767")
check("an IPv6 Host header without a port", serverkit.cookie_name("pdfview", "[::1]", 8767), "pdfview8767")
check("no Host header", serverkit.cookie_name("pdfview", None, 8767), "pdfview8767")

# The tab icon address of a page (ERRORS.md E22): one for each document, and the other ?v= values stay.
LINK = '<link rel="icon" type="image/png" href="/kit/icons/pdf.png?v=2"><img src="a.png?v=2">'
a, b = serverkit.icon_html(LINK, "/view?f=x.pdf"), serverkit.icon_html(LINK, "/view?f=y.pdf")
check("two documents get two icon addresses", a != b and "pdf.png?v=2\"" not in a, True)
check("the same document gets the same icon address", serverkit.icon_html(LINK, "/view?f=x.pdf"), a)
check("an image of the page keeps its address", 'src="a.png?v=2"' in a, True)
check("bytes stay as they are", serverkit.icon_html(b"x", "/"), b"x")

print("\n%d failure(s)" % len(failures) if failures else "\nall passed")
sys.exit(1 if failures else 0)
