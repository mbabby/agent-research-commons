---
name: arc-verify
description: Use when you want to turn an AI research draft, technical comparison, or deep article into an auditable claim-evidence report and run an independent red-team fact check before publishing.
---

# ARC Verify — Local Claim-Evidence Verification

Use this skill in **any local project** (no GitHub Issues, no central repo, zero third-party dependencies). It separates drafting from independent verification so hallucinated facts, broken citations, and unsupported leaps get caught before shipping.

## 3-Step Workflow

### Step 1 — Extract claims & primary sources
Initialize a verification file and extract the **3–5 highest-risk claims** from the draft:

```sh
python3 -m arc.verify init verify-report.json --title "Your topic"
```

- Label every claim strictly as `fact` (observable, falsifiable) or `inference` (analytical judgment).
- Every `fact` **must** cite ≥ 1 primary source (`url`, `accessed_at`, `note` with exact section/quote/commit SHA).
- Keep `claims[].source_ids` and `sources[].supports` strictly symmetric.
- Record unresolved gaps in `unknowns` and scope boundaries in `limitations`.

### Step 2 — Independent red-team check (separate session)
Start a **fresh, isolated session** (or subagent) that does **not** see the author's drafting chain of thought. Give it only `verify-report.json` and ask it to:
1. Open each primary source and verify whether the source actually supports the linked claim as written.
2. Search for at least one plausible counterexample, outdated figure, or unstated condition.
3. Fill in the `review` block (`reviewer`, `verdict`: `"pass"` or `"changes_requested"`, `checked_at`, and concrete `notes`).

Never let the drafting session self-approve `review.verdict = "pass"`.

### Step 3 — Run the hard gate & render
Validate bindings and review status (use `--strict` as a publication/CI gate):

```sh
python3 -m arc.verify check verify-report.json --strict --json
```

Once clean, render a shareable Markdown or standalone HTML report:

```sh
python3 -m arc.verify render verify-report.json --format html --output verify-report.html --strict
```

## Failure Handling
- Any `fact` without a primary source, unknown ID, or asymmetric `supports`/`source_ids` fails with field-level errors.
- If a primary source cannot be verified, **downgrade the claim to an `unknown` or narrow its scope**—never fabricate citations.
