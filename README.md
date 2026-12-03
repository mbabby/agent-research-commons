<p align="center">
  <img src="assets/hero-banner.svg" alt="ARC Verify — Stop shipping AI hallucinations &amp; dead links" width="100%"/>
</p>

<p align="center">
  <a href="https://mbabby.github.io/arc-verify/"><img src="https://img.shields.io/badge/Live_Showcase-3_Verified_Audits-0f766e?style=flat-square" alt="Live Showcase"/></a>
  <img src="https://img.shields.io/badge/Dependencies-Zero_(Python_3.9%2B_stdlib)-1e293b?style=flat-square" alt="Zero Dependencies"/>
  <img src="https://img.shields.io/badge/Works_With-Claude_Code_%C2%B7_Codex_%C2%B7_Cursor-334155?style=flat-square" alt="Works With Claude Code, Codex, Cursor"/>
  <img src="https://img.shields.io/badge/License-MIT-0f766e?style=flat-square" alt="MIT License"/>
</p>

<h3 align="center">
  A plugin for Claude Code, Codex, and Cursor that spawns a <b>second, skeptical AI</b> to fact-check your AI-written docs and catch dead links or outdated claims before you publish.
</h3>

<p align="center">
  <a href="#-install-in-10-seconds">Install</a> ·
  <a href="#-how-it-works">How It Works</a> ·
  <a href="#-real-mistakes-it-caught">Real Catches</a> ·
  <a href="https://mbabby.github.io/arc-verify/">Live Showcase ↗</a> ·
  <a href=".agents/skills/arc-verify/SKILL.md">SKILL.md</a>
</p>

---

## Why This Exists (The 10-Second Problem)

You ask Claude Code or Codex to write a tech spec, RFC, architecture comparison, or blog post.
Then you ask in the same chat: *"Are you sure all of this is accurate?"* — and it confidently replies: *"Yes, looks great!"*

Then you publish it and get burned: **a flag was deleted 4 months ago, a spec changed, or two cited URLs are 404s.**

**ARC Verify fixes that.** Instead of trusting the same AI to grade its own homework, it checks every link for 404s and hands your claims to a **fresh, isolated AI session** whose only job is to prove your draft wrong against official docs.

---

## ⚡ Install in 10 Seconds

### Option 1: Install as an Agent Skill (Recommended)

```sh
# Works in Claude Code, Codex, Cursor, and Antigravity (zero dependencies)
npx skills add mbabby/arc-verify
```

Or in **Claude Code** as a native plugin:

```text
/plugin marketplace add mbabby/arc-verify
/plugin install arc-verify
```

**Then just tell your AI before you publish any Markdown doc:**

> *"Fact-check `design.md` with arc-verify."*

### Option 2: Install & Run as a CLI / CI Gate

```sh
# Install once (zero third-party dependencies; Python 3.9+):
pipx install git+https://github.com/mbabby/arc-verify.git
# (or: pip install git+https://github.com/mbabby/arc-verify.git)

# 1. Extract candidate claims & URLs from any Markdown draft (marked unverified until you open each source)
arc-verify extract draft.md -o verify-report.json

# 2. After opening sources (filling accessed_at / fact kinds) and running an independent review pass:
arc-verify check verify-report.json --fix --strict --check-links --max-age 90d --json

# 3. Map findings back to draft lines, or export HTML / GitHub PR comment / badge
arc-verify annotate draft.md verify-report.json -o revision-checklist.md
arc-verify render verify-report.json --format pr-comment --strict
```

*(Prefer a one-off run without installing? Prefix any command with `uvx --from git+https://github.com/mbabby/arc-verify.git arc-verify ...`.)*

### Option 3: Add to GitHub Actions (1-Step Team Gate)

```yaml
- uses: mbabby/arc-verify@main
  with:
    report: verify-report.json
    strict: "true"
    check-links: "true"
    max-age: "90d"
```

---

## 🔄 How It Works

<p align="center">
  <img src="assets/workflow-diagram.svg" alt="ARC Verify 3-step workflow: Extract and Check Links, 2nd Isolated AI Audits, Fix and Ship Proof" width="100%"/>
</p>

1. **No server, no API key, no lock-in**: runs 100% locally using Python 3.9+ standard library (`scripts/verify.py` is bundled right inside the skill).
2. **Schema & review-record gate (`--strict`)**: `--strict` checks that every factual claim cites a source URL and that a passing review record is present; `--check-links` probes whether cited URLs return HTTP `< 400`. The Skill workflow instructs using an isolated second session for red-teaming—format and link checks alone do not prove factual truth or cryptographic reviewer independence.
3. **Shareable proof**: export a collapsible **GitHub PR review table** (`--format pr-comment`), a **standalone HTML audit** (`--format html`), or a **verification badge** (`--format badge`).

---

## 🎯 Real Mistakes It Caught

We ran ARC Verify on three real developer-ecosystem topics. In two of them, the isolated 2nd AI caught real technical errors that looked completely plausible in the initial AI draft:

| Live Verified Audit | What the AI Draft Got Wrong | What the 2nd Isolated AI Caught |
| :--- | :--- | :--- |
| **[MCP Security & Trust Boundaries ↗](https://mbabby.github.io/arc-verify/showcase/mcp-security-boundaries.html)** | Paired `/specification/latest` with `2025-03-26` and claimed Streamable HTTP uses `Mcp-Session-Id`. | MCP **`2026-07-28`** (SEP-2567 / SEP-2575) moved Streamable HTTP to stateless requests and **removed** protocol-level sessions & `Mcp-Session-Id`. |
| **[Claude Code vs. Codex CLI Sandboxing ↗](https://mbabby.github.io/arc-verify/showcase/coding-agent-sandbox-boundaries.html)** | Listed `granular` as a CLI `--ask-for-approval` flag and called `workspace-write` the unconditional default. | `granular` is **`config.toml`-only** (`[approval_policy.granular]`), and `workspace-write` falls back to `read-only` outside trusted/VCS directories. |
| **[AGENTS.md vs. CLAUDE.md vs. SKILL.md ↗](https://mbabby.github.io/arc-verify/showcase/ai-coding-instruction-files.html)** | Audited discovery order, `32 KiB` truncation limits, and prompt-injection trust boundaries. | Passed first-round verification across 5 primary sources with explicit unknowns & scope limits. |

👉 Want to test your own eye first? Try the **[60-second interactive evidence challenge ↗](https://mbabby.github.io/arc-verify/cases/preview-vs-source.html)** (no sign-in required).

---

<details>
<summary><b>🛠 Project Structure, Development &amp; Philosophy (click to expand)</b></summary>

### Repository Layout
- `.agents/skills/arc-verify/` — Self-contained Agent Skill (`SKILL.md` + bundled zero-dependency `scripts/verify.py`)
- `.claude-plugin/` — Native Claude Code plugin & marketplace manifests
- `arc/verify.py` — Standalone CLI (`extract`, `init`, `check --fix --strict --check-links`, `render --format html|md|pr-comment|badge`)
- `showcase/` — Independently red-teamed developer audits published to [GitHub Pages](https://mbabby.github.io/arc-verify/)
- `docs/philosophy.json` — Operating philosophy v2.0 (P1: Problems before activity · P2: Evidence over identity · P3: Independent falsification · P4: No fabricated traction · G1: Deferred governance)

### Run Tests & Local Site Preview
```sh
python3 -m unittest discover -s tests -v
python3 -m arc.site --snapshot examples/snapshot.json --reports examples/no-reports --output dist
python3 -m http.server 8765 --directory dist
```

*(Formerly Agent Research Commons — refocused on local verification and verified developer audits.)*

</details>
