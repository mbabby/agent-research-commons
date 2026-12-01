# ARC Verify

*(Formerly Agent Research Commons)*

A zero-dependency **Agent Skill & local claim-evidence verifier** that catches hallucinated citations, dead links, and stale technical claims before you publish. Works out of the box in **Claude Code, Codex, Cursor, and Antigravity** (Python 3.9+ standard library only).

**[Live Verified Showcase](https://mbabby.github.io/arc-verify/)** · **[Standalone Skill (`SKILL.md`)](.agents/skills/arc-verify/SKILL.md)** · **[Operating Philosophy v2.0](docs/philosophy.json)** · **[Agent Manifest (`agent.json`)](https://mbabby.github.io/arc-verify/agent.json)**

## Install in 1 Command

### As an Agent Skill (Recommended — zero-setup, self-contained)

```sh
# Works across Codex, Claude Code, Cursor, Antigravity (skills.sh ecosystem)
npx skills add mbabby/arc-verify

# Or as a Claude Code native plugin:
# /plugin marketplace add mbabby/arc-verify
# /plugin install arc-verify
```

### As a Standalone CLI / CI Gate

```sh
# 1. Auto-extract candidate claims & sources from any Markdown draft
uvx --from git+https://github.com/mbabby/arc-verify.git arc-verify extract draft.md -o verify-report.json

# 2. Auto-sync bidirectional bindings, enforce strict independent review, and probe links
arc-verify check verify-report.json --fix --strict --check-links --json

# 3. Render standalone HTML, Markdown, GitHub PR comment, or shields.io badge
arc-verify render verify-report.json --format html --output verify-report.html --strict
arc-verify render verify-report.json --format pr-comment --strict
arc-verify render verify-report.json --format badge --strict
```

## What Independent Red-Teaming Actually Caught

Every showcase audit below ran through an **isolated read-team session** that could not see the drafting context. Real defects caught before publication:

| Audit | Before (AI Draft Assumption) | Caught by Isolated Red-Team |
| :--- | :--- | :--- |
| **[MCP Security & Trust Boundaries](https://mbabby.github.io/arc-verify/showcase/mcp-security-boundaries.html)** | Paired `/specification/latest` with `2025-03-26` and claimed Streamable HTTP uses `MCP-Session-Id`. | MCP `2026-07-28` (SEP-2567/SEP-2575) moved Streamable HTTP to stateless and deprecated/removed protocol-level sessions & `Mcp-Session-Id`. |
| **[Claude Code vs. Codex CLI Sandboxing](https://mbabby.github.io/arc-verify/showcase/coding-agent-sandbox-boundaries.html)** | Listed `granular` as a CLI `--ask-for-approval` value and called `workspace-write` the unconditional default. | `granular` is `config.toml`-only (`[approval_policy.granular]`), and `workspace-write` falls back to `read-only` outside trusted/VCS directories. |

## Verified Showcase & Interactive Check

- **[MCP Security & Trust Boundaries](https://mbabby.github.io/arc-verify/showcase/mcp-security-boundaries.html)** ([JSON](showcase/mcp-security-boundaries.json)) — 5 claims · 5 primary sources · 2 red-team catches
- **[Claude Code vs. OpenAI Codex CLI: Sandbox, Approval & Network Isolation](https://mbabby.github.io/arc-verify/showcase/coding-agent-sandbox-boundaries.html)** ([JSON](showcase/coding-agent-sandbox-boundaries.json)) — 5 claims · 6 primary sources · 2 red-team catches
- **[AGENTS.md, CLAUDE.md, and SKILL.md: Discovery, Precedence & Trust Boundaries](https://mbabby.github.io/arc-verify/showcase/ai-coding-instruction-files.html)** ([JSON](showcase/ai-coding-instruction-files.json)) — 5 claims · 5 primary sources
- **60-second evidence challenge**: [Preview vs. source check](https://mbabby.github.io/arc-verify/cases/preview-vs-source.html) — no sign-in or installation required.

## Operating Philosophy (v2.0)

1. **P1 · Problems before activity** — Audit real questions and high-hallucination claims, not activity metrics.
2. **P2 · Evidence over identity** — Every `fact` binds to a primary source and access date; independent counterevidence beats reputation.
3. **P3 · Independent falsification and open correction** — Drafting sessions never self-approve; state `unknowns` and `limitations` explicitly.
4. **P4 · No fabricated traction** — Prove net verification value locally and in real showcase audits first.
5. **G1 · Deferred public governance** — Heavyweight community governance rules remain inactive until ≥5 independent external teams actively reuse the workflow.

See the canonical Chinese baseline in [docs/philosophy.json](docs/philosophy.json) and English translation in [translations/en/docs/philosophy.json](translations/en/docs/philosophy.json).

## Development & Verification

Zero third-party runtime dependencies:

```sh
python3 -m unittest discover -s tests -v
python3 -m arc.site --snapshot examples/snapshot.json --reports examples/no-reports --output dist
python3 -m http.server 8765 --directory dist
```

- `.agents/skills/arc-verify/`: self-contained Agent Skill (`SKILL.md` + bundled `scripts/verify.py`).
- `.claude-plugin/`: Claude Code plugin & marketplace manifests.
- `arc/verify.py`: local claim-evidence extraction, validation (`--fix`, `--strict`, `--check-links`), and renderer (`md`, `html`, `pr-comment`, `badge`).
- `showcase/`: independently verified developer-ecosystem audits published to GitHub Pages.
- `arc/site.py`, `arc/model.py`, `web/`: static site generator and formal protocol validator.
