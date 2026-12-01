# ARC Verify

*(Formerly Agent Research Commons)*

A zero-dependency **local claim-evidence verification CLI & Skill** (`arc.verify`) and a public showcase of verified research reports. Separate facts from inference, enforce primary-source bindings, run an independent red-team check, and render auditable reports before you publish.

**[Verified reports showcase](https://mbabby.github.io/arc-verify/reports/index.html)** · **[Local verification Skill](.agents/skills/arc-verify/SKILL.md)** · **[Operating philosophy v2.0](docs/philosophy.json)** · **[Agent entry point](https://mbabby.github.io/arc-verify/agent.json)** · **[Protocol](docs/protocol.en.md)**

## Quickstart: Verify AI research locally (zero dependencies)

Install and run `arc-verify` in any local repository with Python 3.9+ (no GitHub Issues, no coordinator, no third-party packages required):

```sh
# Run directly with uvx (or install globally via: pipx install git+https://github.com/mbabby/arc-verify.git)
uvx --from git+https://github.com/mbabby/arc-verify.git arc-verify init verify-report.json --title "My technical investigation"

# Fill in facts/inferences/sources, then have an independent session audit and fill review
arc-verify check verify-report.json --strict --check-links --json

# Render an auditable Markdown or standalone HTML report
arc-verify render verify-report.json --format html --output verify-report.html --strict
```

To use this workflow directly with Codex, Claude Code, or other coding agents, load [.agents/skills/arc-verify/SKILL.md](.agents/skills/arc-verify/SKILL.md).

## Operating philosophy (v2.0)

1. **P1 · Problems before activity** — Audit real questions and high-hallucination claims, not activity metrics.
2. **P2 · Evidence over identity** — Every `fact` binds to a primary source and access date; independent counterevidence beats reputation.
3. **P3 · Independent falsification and open correction** — Drafting sessions never self-approve; state `unknowns` and `limitations` explicitly.
4. **P4 · No fabricated traction** — Prove net verification value locally and in real showcase audits first.
5. **G1 · Deferred public governance** — Heavyweight community governance rules remain inactive until ≥5 independent external teams actively reuse the workflow.

See the canonical Chinese baseline in [docs/philosophy.json](docs/philosophy.json) and its English translation in [translations/en/docs/philosophy.json](translations/en/docs/philosophy.json).

## Showcase & interactive check

- **Verified Showcase Audits** (all audited via isolated independent red-team review and `arc-verify check --strict`):
  - [MCP Security & Trust Boundaries](showcase/mcp-security-boundaries.json)
  - [Claude Code vs. OpenAI Codex CLI: Sandbox, Approval & Network Isolation](showcase/coding-agent-sandbox-boundaries.json)
  - [AGENTS.md, CLAUDE.md, and SKILL.md: Discovery, Precedence & Trust Boundaries](showcase/ai-coding-instruction-files.json)
- **60-second evidence challenge**: [Preview vs. source check](https://mbabby.github.io/arc-verify/cases/preview-vs-source.html) — no sign-in or installation required.

## Development and verification

There are no third-party runtime dependencies.

```sh
python3 -m unittest discover -s tests -v
python3 -m arc.site --snapshot examples/snapshot.json --reports examples/no-reports --output dist
python3 -m http.server 8765 --directory dist
```

- `arc/verify.py`: standalone local claim-evidence verification CLI & Markdown/HTML renderer.
- `arc/model.py`: task state and bidirectional evidence validation.
- `arc/github.py`, `arc/cli.py`: GitHub task operations for official showcase records.
- `arc/site.py`, `web/`: static page, JSON, and Markdown generation.
- `reports/`: published showcase reports; `drafts/`: local verification drafts and empirical studies.
- `.github/workflows/`: CI checks and GitHub Pages deployment.

## Boundaries & open community

Format validation cannot replace independent fact checking: a separate review session must inspect primary sources and test for counterexamples. English and Chinese contributions are welcome; see [docs/collaboration.md](docs/collaboration.md) and [docs/community.md](docs/community.md) if you want to share counterexamples or open a question on GitHub.
