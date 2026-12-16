# Versions, pinning and upgrading: `diff_rules`

A topic of the Marina usage notes for assistants ([SKILL.md](https://raw.githubusercontent.com/David-Marina/marina-rules/main/SKILL.md)),
and the reference the README points to for upgrades.

## Two packages

Marina is two packages, like the time-zone database and its readers. **`marina-rules`** is the one you install and
upgrade: it holds the rules and is versioned by date (`YYYY.MM.DD`), with a release whenever the data changes —
usually weekly. **`marina-rules-core`** is the code that reads them (lookups, the fill checker, the adapters, the
command line): semantic versions from `1.0.0`, released only when a feature or a fix is ready. `marina-rules` depends
on it, so `pip install marina-rules` installs both; `pip install -U marina-rules-core` takes a new code release
without waiting for the next data release. You import `marina_rules` either way. At import the code checks that it can
read the installed data and, if not, says which of the two packages to upgrade. Releases up to 2026.11.16 were one
package holding both; `pip install -U marina-rules` upgrades from them like from any other version.

`mr.DATA_DIR` is the installed data directory. A result meant to be reproduced pins both versions it ran under.

## Running from a source checkout

A source checkout has no precompiled dataset, so the first load in each process parses the YAML (a few seconds, more on slow machines); `pip install marina-rules` ships the precompiled file. `python scripts/vendor_data.py --data` generates `packages/marina-rules/marina_rules/data/compiled.json`; copying that file into the checkout’s `data/compiled.json` enables the same fast path; once a YAML file is edited, Marina warns and reads the YAML instead.

## Pinning an older dataset

This core requires datasets with schema 1.3 or later (currently supported: 1.3); older schemas fail at import with
`IncompatibleData` and `pip install -U marina-rules`. **Pinning only an older dataset is not enough:** the datasets
2026.11.23 and 2026.12.07 accept any `marina-rules-core` below 2, so `pip install "marina-rules==2026.12.07"`
installs the newest core, which reads datasets from 2026.12.14 and refuses that one at import (`pip check`
reports nothing). Pin both versions the citation names; without a citation, `marina-rules-core==1.1.0` reads the
datasets before 2026.12.14. The import error says both. A citation without `code:` comes from a release up to
2026.11.16, which carried its own code: `marina-rules==<version>` alone pins it.

`data/MIN_CODE_VERSION` declares the oldest compatible core as ASCII `X.Y.Z` integers without leading zeros and with
exactly one final LF newline. It is shipped with the data and checked at import by both packages; it must equal the
dependency and MCP-extra lower bounds. An older core raises `IncompatibleData` (an `ImportError`) with
`pip install -U marina-rules-core`. Malformed versions are refused; a missing file explicitly means no minimum declared
by legacy data. Console scripts and `python -m …` exit 1 with Python's normal traceback ending in `IncompatibleData` and
the upgrade instruction. This file is outside the rule digest. Use `import marina_rules` for protection even with an
already-published older core; that older core cannot protect a direct `import marina_rules_core` retroactively.

## Which version to use

- **Research you will publish or compare later:** pin both versions the citation names
  (`pip install "marina-rules==<data version>" "marina-rules-core==<code version>"`) and cite it.
- **Anything that asks about recent or current dates:** upgrade weekly (`pip install -U marina-rules`) and pass
  `require_tracked=True`. An installed version knows the last date its sources were checked (`tracked_through`); asked
  about a later date it warns that the answer is carried forward, and with `require_tracked=True` it refuses instead.
- **The code:** `pip install -U marina-rules` upgrades it only when the new data requires it. To take a code release
  sooner — a new function, a fix — run `pip install -U marina-rules-core`; its CHANGELOG entry
  (`## [marina-rules-core X.Y.Z]`) says what changed and whether any answer differs. Upgrading only the code works
  while the installed dataset is one the new code reads: core 1.2.0 and 1.2.1 read datasets from 2026.12.14 on.

A published version is not deleted. When one turns out to give wrong answers, the release that fixes it says so at
the top of its [CHANGELOG](https://github.com/David-Marina/marina-rules/blob/main/CHANGELOG.md) entry, with what to
re-run. Each CHANGELOG entry opens with three lines: which rules changed, what was corrected, and whether anything is
incompatible.

## Comparing two versions

```bash
python -m marina_rules.diff <old> <new>   # git tags of this repository, or directories holding the data
```

`python -m marina_rules.diff <from> <to>` lists every change between two tags of this repository (or two directories
holding the data) and classifies each as **correction** (Marina was wrong about the past — results computed under the old
version on that interval were computed with a wrong rule), **regime_change** (the rule itself changed
on that date), **coverage_added**, **rename**, **bookkeeping** or **metadata**, with separate **publication**, **verification** and registry kinds. It ends with the
`(market, scope, rule, interval)` list you must re-run. Both versions are pinned by dataset digest.
Marina does not estimate P&L impact; that is what the interval is for.

With the package installed, compare the dataset you had with the one you have now. Before upgrading, note the data
version (`marina-rules version`); afterwards fetch the old one and diff the two directories:

```bash
pip download "marina-rules==<old version>" --no-deps -d old/ && python -m zipfile -e old/*.whl old/
python -m marina_rules.diff old/marina_rules/data "$(python -c 'import marina_rules as mr; print(mr.DATA_DIR)')"
```

Keep both citations (old and new) in the re-run report.

## Decisions written for contract 1

Code that reads decisions and was written for `marina-rules-core` 1.1.0 or earlier meets three new things from 1.2.0: a
`DETERMINED` decision may have `record_id: null` and `record_ids`, the status `MARKET_REQUIRED` (in Python
`MarketRequired`, not a `KeyError`), and `reason_code` on refusals. Worked examples for Python, the command line and MCP:
[docs/MIGRATING-DECISIONS-V2.md](https://github.com/David-Marina/marina-rules/blob/main/docs/MIGRATING-DECISIONS-V2.md).

## Reading the diff

Read the `kind` of each change for its record or registry explanation; use `rerun_intervals` for the
actual changed-answer dates. `rerun_all_dates` names only entry-level registry effects that cannot
be bounded by dates. `tracking_changes` separately lists warning/refusal changes and never requests
a rule-value re-run. Diagnostic-only gap edits need no re-run.

`diff_rules(from_version, to_version, rule=None, scope=None, *, repo=None)` accepts
an explicit local clone through `repo`; the CLI spells this `--repo PATH`. Without it, Git refs
are resolved in the work tree containing the current working directory, including when installed
outside that clone. Two existing data directories need no Git. Inputs with no rule records, empty or
unknown YAML files, malformed supported metadata or missing required tracking files are refused;
non-YAML auxiliary files are ignored. A missing VERSION is allowed and appears as null in
`release_date: {from, to}` (unknown in text output).

Record changes and answer changes are separate: `rerun_intervals` are maximal half-open runs of
changed values, units, verification or publication visibility, plus dated registry effects; renames
within one scope alone do not change an answer. Registries are compared entry by entry.
`rerun_all_dates` names only the changed registry targets whose dates cannot be bounded, deduplicated
by market/scope/rule; a null rule includes all rules of that target. A null market or scope means all
markets or scopes covered by that entry, for example a global rule definition.
Known-gap edits are listed by gap id and their declared market/scope/rule/range; diagnostic-only
changes do not request a re-run. Publication changes cover every `as_of` cutoff, including cutoffs
before or after the trading date.

`tracking_changes` is separate from both re-run lists: moving a date from a to b affects
`(min(a,b), max(a,b)]`, written as a half-open date interval. Entry arrival/removal follows the
warning/refusal behavior of the answering records. Its `cause` is `tracking_entry` for entry changes or
`release_date` for release-day changes affecting untracked closed records, including when tracking files are
unchanged. Release-date attribution holds tracking fixed to the new version on both sides and changes only
the release day, retaining only dates where the two actual versions also differ. This excludes
release effects canceled by tracking edits. Tracking-entry attribution is the actual changed-date set minus those
release-date dates. The two causes have disjoint intervals whose union is the actual changed-date set; empty
causes are omitted. `intervals` gives the exact runs, while `from`/`to` gives their envelope. `intervals: null` with
null endpoints and a `note` means a required release date is unknown, so closed-record dates cannot be bounded.
Tracking has its own hash and does not change the dataset digest.

`layers` says, for each of `records`, `registry`, `tracking` and `core_behaviour`, whether it was `compared` or
`needs_review` (with a `reason`), and `needs_review` lists the latter. An empty list of changes says nothing about a
layer named there. `core_behaviour` always is: this tool compares data, and `min_code_version: {from, to}` (null when a
version declares none) shows whether the newer data needs a newer `marina-rules-core`. If the core you run changed too,
read its CHANGELOG entries.

A new registry file kind is reported once in `schema_migration`; record comparison still runs in full. When
`schema_migration` is present, `registry_answers_compared: false` means the new registry files were not compared;
answers depending on them may differ. Read the newer version's changelog before deciding what to rerun. Upgrading an
existing scope file still compares the shared legacy constraints; only fields introduced by the new schema start with
that version. Introducing or completely removing tracking files is a migration (`files_added` / `files_removed`), with
no entry-level tracking changes. Scope markets come from the entry, then its records across both versions, then the
file header. Added/removed scope entries remain in `changes`; their records provide dated coverage changes, without an
all-date re-run. The text report says `no changes` for an empty comparison, labels every target by market and
combines identical changes.

`--scope X` follows each rule's declared lookup, price, candidate and statutory-transfer routes in
both versions, only within X's own markets. Routes select stored scopes in one hop, as product queries
do. `scope_filter.expanded` is `{rule: [storage scopes]}`; it lists only targets different from X and
omits rules with no such targets. With `--rule`, it lists only that rule. Global registry changes are
retained only for rules queried in X's markets; each market gets one requested-scope target in
`rerun_all_dates`, rather than one target per storage route. `scope_filter.notes` identifies versions
with no routing declaration, which contribute only the literal requested scope.
