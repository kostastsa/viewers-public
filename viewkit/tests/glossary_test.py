"""Test of viewkit/glossarykit.py: the parser of GLOSSARY.md and the search for the file. No server.
Run: python3 tests/glossary_test.py"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import glossarykit as g  # noqa: E402

failures = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        failures.append(name)


TEXT = """# Glossary

Text before the tables.

| Code | Name | Definition | Source |
|---|---|---|---|
| []{#code-A1}A1 | Masked energy | The `MLP` model of **all** marginals. | [plan](plan.md) 3.1 |
| E0a | Fidelity | The fidelity of A1. | plan |
| []{#code-D}D1–D17 | Decisions | The decisions. | DECISIONS.md |
| LR1-LR2 | Literature | The review tasks. | TODO.md |
| CI | Conditional independence | x and y are independent given z. | standard |

| Term | Definition |
|---|---|
| ETIA-JAX | A port of ETIA \\| to JAX. |

| Other | Table |
|---|---|
| X9 | not a glossary table |
"""
e = {x["code"]: x for x in g.parse(TEXT)}
check("a table with Code and Definition gives entries", {"A1", "E0a", "D1–D17", "LR1-LR2", "CI"} <= set(e), sorted(e))
check("a table with Term and Definition gives entries", "ETIA-JAX" in e)
check("a table without Definition gives no entries", "X9" not in e)
check("the anchor of a row", e["A1"]["anchor"] == "code-A1" and e["E0a"]["anchor"] == "")
check("the Markdown of a cell becomes plain text",
      e["A1"]["definition"] == "The MLP model of all marginals." and e["A1"]["source"] == "plan 3.1", e["A1"])
check("an escaped pipe stays in the cell", e["ETIA-JAX"]["definition"] == "A port of ETIA | to JAX.", e["ETIA-JAX"])
check("a range row is a family (en dash and hyphen)", e["D1–D17"]["family"] == "D" and e["LR1-LR2"]["family"] == "LR")
check("a code row is not a family", e["A1"]["family"] == "" and e["CI"]["family"] == "")

with tempfile.TemporaryDirectory() as t:
    root = Path(t)
    (root / "proj" / "docs" / "deep").mkdir(parents=True)
    (root / "proj" / ".git").mkdir()
    (root / "proj" / "GLOSSARY.md").write_text(TEXT)
    check("find: the glossary of a parent folder", g.find(root / "proj" / "docs" / "deep", root) == root / "proj" / "GLOSSARY.md")
    (root / "other").mkdir()
    (root / "GLOSSARY.md").write_text(TEXT)
    check("find: the search stops at the root of the repository",
          g.find(root / "proj" / "docs", root) == root / "proj" / "GLOSSARY.md")
    (root / "proj" / "GLOSSARY.md").unlink()
    check("find: no glossary above the root of the repository", g.find(root / "proj" / "docs", root) is None)
    check("find: the stop folder (the root of the server) is searched last", g.find(root / "other", root) == root / "GLOSSARY.md")
    check("find: nothing outside the stop folder", g.find(root / "other", root / "other") is None)
    check("read: a missing file gives no entries", g.read(root / "nothing.md") == [])

print(f"\n{len(failures)} failure(s)" if failures else "\nall ok")
sys.exit(1 if failures else 0)
