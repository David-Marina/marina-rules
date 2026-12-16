"""Where things sit in the two READMEs. Notes used to be appended after the last section (2026.12.14 shipped the
adapter reference below the dedication); the last lines are fixed so that a new note has to find its own place."""
from pathlib import Path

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
