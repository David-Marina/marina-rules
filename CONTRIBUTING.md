# Contributing to Marina

Marina is a commons. It works only if many people who actually trade in a market keep its rules honest. Thank you for being one of them.

## The one rule

**Every record cites a primary source, and every source is pinned by hash.** A pull request that adds or changes a rule must link the exchange / ministry / depository notice that states the value and the effective date, include the sentence that says so verbatim in `quote`, and include the content hash of the fetched document in `content_sha256` (text hash for HTML, byte hash for PDF — computed by `scripts/hash_source.py`, so CMS re-renders don't break it). Secondary sources (news, wikis, blogs, other repositories) may be added as supporting evidence but cannot by themselves raise a record above `unverified`.

This is enforced by the loader, by the tests, and by CI — a `verified` or `single-source` record with a source lacking `content_sha256` or `quote` makes the whole dataset refuse to load. Reachability of the URL from any particular network is *not* required; the hash is the durable evidence. To compute it:

```bash
python scripts/hash_source.py https://www.szse.cn/... --quote "the sentence you are citing"
```

If you cannot find the primary source, you may still contribute the record at `verification: unverified` with the best secondary sources you have and a clear `notes` field. An honest `unverified` is far more useful than a confident guess.

## What to contribute

- A new rule record (price limit, fee, session, tick/lot, settlement, margin) for any market.
- A source for an existing `unverified` or `single-source` record (this is the most valuable contribution right now). The [verification queue](https://david-marina.github.io/marina-rules/verify/index.html) lists them, in an order computed from the data.
- A correction, with the source that shows the current record is wrong.
- A violation found by `scripts/audit_bars.py` against your own data, with the example rows.

Please do **not** contribute: constituent lists, ST/suspension lists, prices, adjustment factors, or anything derived from licensed data. See *Scope* in the README.

## How

Not ready to edit YAML? Open an issue instead — there are forms for a wrong rule, a missing rule, a rule an
exchange has changed and a record checked against its source. Each asks for the official source, which is what a record is built from.

1. One record (or one closely related group) per pull request. Small PRs get merged; large ones get discussed.
2. Edit the YAML under `data/<market>/`. Follow [`docs/SCHEMA.md`](docs/SCHEMA.md). Ids are stable: `<market>.<family>.<scope>.<effective_from>`.
3. Add the source(s):
   ```yaml
   sources:
     - url: https://www.szse.cn/...
       publisher: SZSE
       title: 深圳证券交易所创业板交易特别规定
       date: 2020-06-12
       kind: official          # official | secondary
       quote: "创业板股票竞价交易实行价格涨跌幅限制，涨跌幅限制比例为20%"
       content_sha256: <REQUIRED — output of scripts/hash_source.py; 64 hex chars>
       hash_kind: text          # text (HTML, extracted) | bytes (PDF/DOCX)
   ```
   `quote` must be text that actually appears in the source. Do not paraphrase inside `quote`.
4. Set `verification` honestly per the table in the README. Maintainers may lower it; they will say why.
5. Run `pytest -q` and `python scripts/audit_bars.py data/samples/cn_bars`. CI runs the same.
6. Open the PR. Describe what the rule is, where you found it, and what it changes for a backtest.

## Verify an existing record

Checking a record that is already in the data needs no new YAML unless something changes. For one record:

1. Find it by its id: `grep -n -A40 "id: <record id>" data/*/*.yaml`, or its rule page (linked from the queue). Note `value`, `effective_from`, `effective_to`, `notes`, and for each source its `url`, `quote`, `content_sha256` and `hash_kind`.
2. Open the `url`. Find the sentence in `quote` (search for a few of its words; text taken from a PDF may carry extra spaces or line breaks). Read enough around it to see that it states this value, for these instruments, from this date.
3. Compute the hash: `python scripts/hash_source.py <url> --quote "<a part of the quote>"`. It prints `content_sha256` and `hash_kind` and, for an HTML page, whether the quote is found verbatim. For a PDF (`hash_kind: bytes`) leave out `--quote`: the script hashes the bytes and cannot search them, so check the sentence by eye. If the site refuses the script, save the document from a browser (an HTML page as "HTML only" or "page source") and add `--file <saved file>`. Do not use `shasum` for an HTML page: its hash is of the extracted text, not of the file.
4. Write down what you found:
   - **It agrees** — the hash is the record's `content_sha256` and the sentence says what the record says. Report it with the record id, the source and the hash you computed. If you have a further source that states the value and the date, add it in a pull request (with its own `quote` and `content_sha256`) and say which level the record then meets, per the table in the README; maintainers decide the level.
   - **It disagrees** — the sentence states another value or date. Do not edit the record's existing source; report what the source says, with the sentence, or open a pull request that changes the record and cites it.
   - **It cannot be found** — the page is gone, the hash differs, or the sentence is not there. Report what you opened, the hash you computed and what the page says instead. Do not lower the level or replace the hash yourself: a different hash can mean the document changed after it was cited.

Without editing YAML: the issue form *A record checked against its source* takes a check that agrees or a source that cannot be found; *A rule is wrong* takes a disagreement.

Example, `cn.limit.relisted_day1_main.szse.2026-07-06`: value `unlimited` from `2026-07-06`, open-ended, `single-source`. Its second source is the SZSE notice `https://www.szse.cn/lawrules/rule/allrules/bussiness/t20260424_620190.html`, `hash_kind: text`, `content_sha256: 20cac3846a4cdc96639cc8f0c1fb8ea0b6857b2055368a62253248bee2a40c07`, quoting `本规则自2026年7月6日起施行。`

```bash
python scripts/hash_source.py https://www.szse.cn/lawrules/rule/allrules/bussiness/t20260424_620190.html --quote "本规则自2026年7月6日起施行。"
```

It agrees if the script prints that `content_sha256`, `hash_kind: text` and `FOUND verbatim`. That sentence gives the date. The value comes from the first source, a PDF (`hash_kind: bytes`, `content_sha256: 9b66f8b0db70f84a25ef1ccb4ee2351001724e408117552d75f6d8993483c586`): its quoted list of cases without a price limit includes `（二）重新上市首日`. The record's notes say why it is `single-source`: "the rule and its commencement notice are from the same exchange".

## Review

A maintainer will check the source says what the record says, that the interval does not overlap an existing record of the same key, and that the audit still passes. Expect questions; they are about the source, never about you.

Changes to `verified` records require two maintainer approvals.

## Code of conduct

Be precise and be kind. Disagreements are settled by sources, not by seniority. Harassment of any kind is not tolerated.
