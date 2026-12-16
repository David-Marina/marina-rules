"""Where things sit in the two READMEs. Notes used to be appended after the last section (2026.12.14 shipped the
adapter reference below the dedication); the last lines are fixed so that a new note has to find its own place."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _tail(name, heading):
    text = (ROOT / name).read_text(encoding="utf-8")
    assert text.count("\n" + heading + "\n") == 1
    return text.split("\n" + heading + "\n", 1)[1]


def test_readme_ends_with_the_dedication():
    tail = _tail("README.md", "## About the name")
    assert tail.rstrip().endswith("它对所有人免费，永远如此。不保留任何权利。")
    assert "`" not in tail and "\n#" not in tail


def test_chinese_readme_ends_with_the_licence_section():
    tail = _tail("README.zh-CN.md", "## 许可")
    assert tail.rstrip().splitlines()[-1].startswith("欢迎补充和纠错：") and "--" not in tail


# --- length limits (set 2026-12-16) ------------------------------------------------------------------------------
# Each entry point holds what its reader needs first and points to docs/ for the rest. A limit is not a target, and it
# is not raised to make room: new text belongs in docs/ (a topic under docs/skill/ for assistants), with one sentence
# and a link here at most. Raising a limit is a decision of its own, made in a separate change that gives the reason.
LIMITS = {"SKILL.md": 10_000, "README.md": 25_000, "README.zh-CN.md": 25_000, "llms.txt": 6_000}
README_FIRST_SCREEN = 4_000
HINT = ("new text belongs in docs/ (assistant topics in docs/skill/), with at most a sentence and a link in the entry "
        "point; raising a limit is a decision of its own, made in a separate change with its reason")


def _size(text):
    return len(text.encode("utf-8"))


@pytest.mark.parametrize("name", sorted(LIMITS))
def test_entry_points_stay_within_their_byte_limits(name):
    size = _size((ROOT / name).read_text(encoding="utf-8"))
    assert size <= LIMITS[name], f"{name} is {size} UTF-8 bytes, limit {LIMITS[name]}: {HINT}"


def test_readme_first_screen_stays_short():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    head = re.split(r"^## ", text, maxsplit=1, flags=re.M)[0]
    size = _size(head)
    assert size <= README_FIRST_SCREEN, (
        f"README.md before its first '## ' heading is {size} UTF-8 bytes, limit {README_FIRST_SCREEN}: {HINT}")


def test_skill_lists_exactly_the_topics_that_exist():
    skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    listed = re.findall(r"(?m)^- `([a-z-]+)` — ", skill.split("\n## Read on demand\n", 1)[1])
    assert listed and sorted(listed) == sorted(p.stem for p in (ROOT / "docs" / "skill").glob("*.md"))
