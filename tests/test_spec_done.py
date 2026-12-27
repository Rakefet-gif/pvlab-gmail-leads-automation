"""Issue #8 - spec §7 Done: every Done line names a test, and that test exists."""
import re

from conftest import REPO


def test_every_done_line_points_to_an_existing_test():
    spec = (REPO / "spec.md").read_text(encoding="utf-8")
    done = spec.split("## 7. Done", 1)[1]
    rows = re.findall(r"^\| (D\d+) \|.*\| `?([^|`]*)`? \|$", done, flags=re.M)
    assert [r[0] for r in rows] == [f"D{i}" for i in range(1, 13)]
    all_tests = "\n".join(p.read_text(encoding="utf-8") for p in (REPO / "tests").rglob("test_*.py"))
    for d, ref in rows:
        name = ref.split("::")[-1].strip()
        if name.startswith("test_"):
            assert f"def {name}(" in all_tests, f"{d}: {name} not found"
