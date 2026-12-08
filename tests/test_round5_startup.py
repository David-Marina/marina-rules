"""Startup failures are ordinary ImportErrors for every entry route."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
import marina_rules_core as core

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def site(tmp_path):
    for package in ("marina_rules", "marina_rules_core"):
        shutil.copytree(ROOT / "src" / package, tmp_path / package)
    shutil.copytree(ROOT / "data", tmp_path / "marina_rules/data")
    return tmp_path


def run(site, *args):
    return subprocess.run([sys.executable, "-B", *args], cwd=site,
                          env=dict(os.environ, PYTHONPATH=str(site)),
                          text=True, capture_output=True)


@pytest.mark.parametrize("minimum", [b"99.0.0\n", b"garbage", b"1.1.0\r\n", b"\xff"])
@pytest.mark.parametrize("package", ["marina_rules", "marina_rules_core"])
def test_import_always_raises_catchable_importerror(site, package, minimum):
    (site / "marina_rules/data/MIN_CODE_VERSION").write_bytes(minimum)
    # A real user's module must be able to catch the import failure, also under -m.
    (site / "user_program.py").write_text(
        "try:\n"
        f"    import {package}\n"
        "except ImportError as exc:\n"
        "    assert type(exc).__name__ == 'IncompatibleData'\n"
        "    print(str(exc))\n"
        "else:\n"
        "    raise AssertionError('import unexpectedly succeeded')\n")
    result = run(site, "-m", "user_program")
    assert result.returncode == 0 and not result.stderr
    assert len(result.stdout.splitlines()) == 1
    if minimum == b"99.0.0\n":
        assert result.stdout.rstrip("\n") == (
            f"marina-rules {core.DATA_VERSION} needs marina-rules-core >= 99.0.0; "
            f"installed {core.__version__}. Run: pip install -U marina-rules-core")
    direct = run(site, "-c", f"import {package}")
    assert direct.returncode == 1 and not direct.stdout
    assert "Traceback (most recent call last):" in direct.stderr
    assert direct.stderr.splitlines()[-1] == (
        "marina_rules_core.IncompatibleData: " + result.stdout.rstrip("\n"))


@pytest.mark.parametrize("module,args", [
    ("marina_rules.cli", ["version"]),
    ("marina_rules.check", ["x.csv"]),
    ("marina_rules_core.cli", ["version"]),
])
def test_module_startup_traceback_has_exact_message(site, module, args):
    (site / "marina_rules/data/MIN_CODE_VERSION").write_text("99.0.0\n")
    result = run(site, "-m", module, *args)
    assert result.returncode == 1 and not result.stdout
    assert "Traceback (most recent call last):" in result.stderr
    assert result.stderr.splitlines()[-1] == (
        f"marina_rules_core.IncompatibleData: marina-rules {core.DATA_VERSION} "
        f"needs marina-rules-core >= 99.0.0; installed {core.__version__}. "
        "Run: pip install -U marina-rules-core")
