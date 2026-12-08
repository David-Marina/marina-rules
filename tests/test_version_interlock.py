"""C-1: the data-owned guard works even when the core lacks a guard."""
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
import marina_rules as mr
import marina_rules_core as core

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def dataset(tmp_path):
    path = tmp_path / 'data'
    path.mkdir()
    (path / 'VERSION').write_text(mr.DATA_VERSION + '\n')
    (path / 'SCHEMA').write_text('1.3\n')
    (path / 'MIN_CODE_VERSION').write_text('1.1.0\n')
    return path


@pytest.mark.parametrize('version,ok', [('1.0.0', False), ('1.1.0', True), ('1.2.0', True), ('1.10.0', True)])
def test_C_1_both_guards(dataset, monkeypatch, version, ok):
    monkeypatch.setattr(core, '__version__', version)
    for guard in (lambda: core._check_data(str(dataset)), lambda: mr._check_code_version(dataset, core.__version__)):
        if ok:
            guard()
        else:
            with pytest.raises(mr.IncompatibleData, match=r'needs marina-rules-core >= 1.1.0; installed 1.0.0. Run: pip install -U marina-rules-core'):
                guard()
    assert issubclass(mr.IncompatibleData, ImportError)
    assert core.IncompatibleData is mr.IncompatibleData


@pytest.mark.parametrize('text', ['', '1.1', 'v1.1.0', '1.1.0rc1', '1.1.0 garbage', '１.1.0', '1.1.0\n\n', ' 1.1.0'])
def test_malformed_minimum_is_refused(dataset, text):
    (dataset / 'MIN_CODE_VERSION').write_text(text)
    for guard in (lambda: core._check_data(str(dataset)), lambda: mr._check_code_version(dataset, core.__version__)):
        with pytest.raises(mr.IncompatibleData):
            guard()


@pytest.mark.parametrize('version', ['1.2', '1.2.0rc1', 'v1.2.0', 'nan', None])
def test_malformed_installed_version_is_refused(dataset, version, monkeypatch):
    monkeypatch.setattr(core, '__version__', version)
    with pytest.raises(mr.IncompatibleData):
        core._check_data(str(dataset))


def test_absent_minimum_is_explicit_legacy_case(dataset, monkeypatch):
    (dataset / 'MIN_CODE_VERSION').unlink()
    monkeypatch.setattr(core, '__version__', '1.0.0')
    assert core._check_data(str(dataset)) == mr.DATA_VERSION
    assert mr._check_code_version(dataset, '1.0.0') is None


@pytest.mark.parametrize('entry', ['marina-rules', 'marina-check', 'marina-rules-mcp'])
@pytest.mark.parametrize('old_core', [True, False])
def test_C_1_console_entry_points_raise_with_traceback(tmp_path, entry, old_core):
    site = tmp_path / 'site'
    site.mkdir()
    pkg = site / 'marina_rules'
    shutil.copytree(ROOT / 'src/marina_rules', pkg)
    shutil.copytree(ROOT / 'data', pkg / 'data')
    if old_core:
        # No guard, exception class or new reader in this simulated already-published core.
        (site / 'marina_rules_core.py').write_text(
            '__version__ = "1.0.0"\nDATA_DIR = ' + repr(str(pkg / 'data')) + '\n')
    else:
        shutil.copytree(ROOT / 'src/marina_rules_core', site / 'marina_rules_core')
        (pkg / 'data/MIN_CODE_VERSION').write_text('99.0.0\n')
    module = {'marina-rules': 'cli', 'marina-check': 'check', 'marina-rules-mcp': 'mcp_server'}[entry]
    script = tmp_path / entry
    script.write_text('from marina_rules.' + module + ' import main\nraise SystemExit(main())\n')
    result = subprocess.run([sys.executable, '-B', str(script), '--help'], cwd=ROOT,
                            env=dict(os.environ, PYTHONPATH=str(site)), text=True, capture_output=True)
    assert result.returncode == 1 and result.stdout == ''
    minimum = (pkg / 'data/MIN_CODE_VERSION').read_text().rstrip('\n')
    installed = '1.0.0' if old_core else core.__version__
    message = (f'marina-rules {mr.DATA_VERSION} needs marina-rules-core >= {minimum}; '
               f'installed {installed}. Run: pip install -U marina-rules-core')
    assert 'Traceback (most recent call last):' in result.stderr
    assert result.stderr.splitlines()[-1].split(': ', 1)[1] == message


def test_minimum_is_shipped_and_does_not_change_digest(tmp_path):
    spec = importlib.util.spec_from_file_location('vendor', ROOT / 'scripts/vendor_data.py')
    vendor = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(vendor)
    data = Path(vendor.vendor_data(str(tmp_path / 'package')))
    import re
    dependency = re.search(r'marina-rules-core>=([^,]+),', (ROOT / 'packages/marina-rules/pyproject.toml').read_text())[1]
    assert (data / 'MIN_CODE_VERSION').read_text() == dependency + '\n'
    assert '"data/MIN_CODE_VERSION"' in (ROOT / 'packages/marina-rules/pyproject.toml').read_text()
    digest = core._digest_dir(str(data))
    (data / 'MIN_CODE_VERSION').write_text('99.0.0\n')
    assert core._digest_dir(str(data)) == digest == mr.dataset_digest()
    assert 'sha256:' + digest[:16] in mr.citation()
