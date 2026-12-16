"""Dataset inventory, provenance, and loader leaf helpers.

Former package globals are resolved through _mr at call time. Loader leaf
helpers retain their source verbatim for the precompiled revision.
"""
from __future__ import annotations

import marina_rules_core as _mr


def _norm_date(v) -> str | None:
    if v is None:
        return None
    return v.isoformat() if hasattr(v, "isoformat") else str(v)[:10]


def _is_pos_int(x) -> bool:
    return isinstance(x, int) and not isinstance(x, bool) and x > 0


def _check_bool(rule: str, value, where: str = "flag") -> None:
    """Validate a boolean flag rule from ``_BOOL_RULES``: exactly ``True`` or ``False``. Raises ``ValueError``."""
    if not isinstance(value, bool):
        raise ValueError(f"{where}: {rule} must be true or false: {value!r}")


def market_prefix_for(market: str | None) -> str:
    """The data/<prefix>/ directory holding the scope registry and known gaps for ``market``: 'hk' for XHKG,
    'us' for XNYS, XNAS and XNYS+XNAS, 'cn' for everything else (including ``None`` and any '+' set that mixes
    families)."""
    market = _mr.require(_mr.read_argument(market, 'market', optional=True))
    return _mr._market_prefix_for_impl(market)


def _market_prefix_for_impl(market: str | None) -> str:
    """Implementation of market_prefix_for for already-read arguments."""
    return _mr.registry.prefix_for(market)


@_mr.lru_cache(maxsize=None)
def known_gaps(market_prefix: str = "cn") -> tuple:
    """Declared gaps: (market, scope, rule, interval) Marina knows it does not cover, with reason and status."""
    _mr.registry.require_prefix(market_prefix)
    c = _mr._compiled()
    if c is not None and market_prefix in c["known_gaps"]:
        return c["known_gaps"][market_prefix]
    return _mr._gaps_from_yaml(_mr.DATA_DIR, market_prefix)


def _notes() -> tuple:
    """(SKILL.md, the directory of its topics): a source checkout's own files, recognised as _locate_data() does, else
    the copies in the installed package; never a SKILL.md that happens to sit two levels above an installed package."""
    here = _mr.os.path.dirname(_mr.os.path.abspath(_mr.__file__))
    root = _mr.os.path.normpath(_mr.os.path.join(here, "..", ".."))
    if (_mr.os.path.basename(_mr.os.path.dirname(here)) == "src" and _mr.os.path.isfile(_mr.os.path.join(root, "pyproject.toml"))
            and _mr.os.path.isfile(_mr.os.path.join(root, "data", "VERSION"))):
        return _mr.os.path.join(root, "SKILL.md"), _mr.os.path.join(root, "docs", "skill")
    return _mr.os.path.join(here, "SKILL.md"), _mr.os.path.join(here, "skill")


def _skill_topics() -> list:
    folder = _mr._notes()[1]
    return sorted(n[:-3] for n in _mr.os.listdir(folder) if n.endswith(".md")) if _mr.os.path.isdir(folder) else []


def skill_text(topic: str | None = None) -> str:
    """The usage notes for assistants and backtest authors (SKILL.md), as shipped with this package; with ``topic``,
    one of the detail pages its section "Read on demand" lists. An unknown topic raises ``ValueError`` naming the
    topics there are."""
    path, folder = _mr._notes()
    if not _mr.os.path.isfile(path):
        raise FileNotFoundError("SKILL.md is not part of this installation")
    if topic is not None:
        topics = _mr._skill_topics()
        if topic not in topics:
            raise ValueError(f"unknown topic {topic!r}; topics: {', '.join(topics)}")
        path = _mr.os.path.join(folder, topic + ".md")
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _digest_dir(data_dir: str) -> str:
    h = _mr.hashlib.sha256()
    for path in _mr._iter_files(data_dir):
        h.update(_mr.os.path.relpath(path, data_dir).encode())
        with open(path, "rb") as fh:
            h.update(fh.read())
    return h.hexdigest()


@_mr.lru_cache(maxsize=None)
def dataset_digest() -> str:
    """SHA-256 over all data files (sorted by relative path). This is what a citation pins. The tracking registries
    (``data/<prefix>/tracking.yaml``) are excluded: they record how far the sources were checked, not a rule."""
    return _mr._digest_dir(_mr.DATA_DIR)


def citation(short: bool = True) -> str:
    """One line to put in any backtest result: which rules, byte-exactly, and which code read them.

    ``rules: marina-rules@<data version> sha256:<digest> code: marina-rules-core@<code version>`` — the data version is
    the marina-rules package (the dataset), the digest the first 16 hex of ``dataset_digest()`` (all 64 with
    ``short=False``), the code version the marina-rules-core package that read it."""
    short = _mr.require(_mr.read_argument(short, 'short', optional=False))
    return _mr._citation_impl(short)


def _citation_impl(short: bool = True) -> str:
    """Implementation of citation for already-read arguments."""
    dg = _mr.dataset_digest()
    return f"rules: marina-rules@{_mr.DATA_VERSION} sha256:{dg[:16] if short else dg} code: marina-rules-core@{_mr.__version__}"

