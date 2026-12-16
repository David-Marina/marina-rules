"""scripts/hash_source.py --file: a saved copy gets the hash a fetched one would."""
import os
import subprocess
import sys

from marina_rules.sourcehash import content_sha256

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def test_a_saved_page_is_hashed_as_its_text(tmp_path):
    page = ("<html><head><title>T</title></head><body><p>" + "the rule takes effect on 6 July. " * 10 + "</p></body></html>").encode()
    saved = tmp_path / "saved.html"
    saved.write_bytes(page)
    url = "https://example.org/rule.html"
    p = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "hash_source.py"), url, "--file", str(saved),
                        "--quote", "takes effect on 6 July"], capture_output=True, text=True)
    want, kind = content_sha256(page, url)
    assert p.returncode == 0, p.stderr
    assert kind == "text" and want in p.stdout and "FOUND verbatim" in p.stdout
