# MCP Security & Trust Boundaries: Auditing Common Developer Assumptions Against the Official Specification

Audits four widespread engineering assumptions about the Model Context Protocol (MCP)—execution sandboxing, tool-annotation trust, stdio vs HTTP authorization, and Streamable HTTP session evolution—directly against versioned and current official MCP specifications.

Evidence as of: 2026-11-30

## Findings

### C1 · Fact

The MCP specification treats tools as arbitrary code execution paths and explicitly states that while MCP itself cannot enforce security principles at the protocol level, implementors (hosts, clients, and servers) SHOULD build explicit consent/authorization flows, access controls, and data protections.

Sources: S1, S2

### C2 · Fact

Under the MCP Tools specification, clients MUST consider tool annotations untrusted unless they come from trusted servers, and for tool invocations there SHOULD always be a human in the loop with the ability to deny execution.

Sources: S2

### C3 · Fact

The MCP OAuth 2.1 authorization specification is OPTIONAL and targets HTTP-based transports only; implementations using the local stdio transport SHOULD NOT follow the HTTP OAuth specification and should instead retrieve credentials from the local environment.

Sources: S3

### C4 · Fact

In protocol revision 2025-03-26, MCP replaced the legacy 2024-11-05 dual-endpoint HTTP+SSE transport with Streamable HTTP on a single endpoint path (with optional Mcp-Session-Id headers across 2025-03-26 through 2025-11-25); subsequently, the 2026-07-28 revision (SEP-2567/SEP-2575) moved Streamable HTTP to a stateless design, deprecating/removing protocol-level sessions and the Mcp-Session-Id header.

Sources: S4, S5

### C5 · Inference

Treating 'supports MCP' as equivalent to 'sandboxed or authenticated tool execution' is a category error: real-world server/tool execution security depends primarily on the implementors' consent UI, OS/container isolation, and server trust boundary rather than MCP protocol conformance alone.

Sources: S1, S2, S3

## Sources

- [S1] [Model Context Protocol Specification — Overview & Security Principles](https://modelcontextprotocol.io/specification/latest) (Accessed 2026-11-30). Security and Trust & Safety section states that MCP itself cannot enforce security principles at the protocol level and that implementors SHOULD build consent/authorization flows, clear documentation, access controls, and data protections.

- [S2] [Model Context Protocol Specification — Tools](https://modelcontextprotocol.io/specification/latest/server/tools) (Accessed 2026-11-30). Tools Security Considerations note that tools represent arbitrary code execution; clients MUST consider ToolAnnotations untrusted unless from trusted servers; and there SHOULD always be a human in the loop with the ability to deny tool invocations.

- [S3] [Model Context Protocol Specification — Authorization](https://modelcontextprotocol.io/specification/latest/basic/authorization) (Accessed 2026-11-30). Authorization is OPTIONAL and based on OAuth 2.1 (with RFC 9728, RFC 8414, RFC 8707) for HTTP-based transports; STDIO implementations SHOULD NOT follow this specification and should obtain credentials from the local environment.

- [S4] [Model Context Protocol Specification (2025-03-26) — Transports](https://modelcontextprotocol.io/specification/2025-03-26/basic/transports) (Accessed 2026-11-30 · Published 2025-03-26). Introduced Streamable HTTP on a single endpoint path (with optional Mcp-Session-Id header) to supersede the deprecated 2024-11-05 dual-endpoint HTTP+SSE transport.

- [S5] [Model Context Protocol Specification (Latest / 2026-07-28 Stateless Transition) — Transports](https://modelcontextprotocol.io/specification/latest/basic/transports) (Accessed 2026-11-30 · Published 2026-07-28). Documents the 2026-07-28 stateless transition (SEP-2567 / SEP-2575) deprecating/removing protocol-level sessions and the Mcp-Session-Id header in favor of stateless requests and explicit state handles.

## Method

Extracted 4 falsifiable factual claims and 1 analytical inference from common developer misconceptions around MCP adoption, bound each factual claim to official specification pages on modelcontextprotocol.io, and ran an isolated independent red-team review (which returned changes_requested on the first pass for stale 2025-03-26 transport/session wording and RFC 2119 precision) before re-verification.

## Unknowns and disagreements

- Actual compliance rates across commercial MCP hosts (e.g., whether default auto-approve modes bypass per-tool consent in practice) are not measured in this spec-level audit.
- Although the 2025-11-25 specification shipped OAuth Client ID Metadata Documents and OpenID Connect Discovery 1.0, real-world adoption across major MCP providers remains uneven and evolving.

## Limitations

- This report audits normative requirements in the official MCP specification as of 2026-11-30; it does not benchmark runtime OS/container sandboxes of specific hosts such as Claude Code, Codex CLI, or Cursor.
- C1 and C5 address server/tool execution isolation; they are distinct from MCP Apps UI rendering (which specifies sandboxed iframes for returned HTML UI) and MCP Roots (which declare workspace boundaries as advisory hints rather than enforced security isolation).
- Canonical '/latest' URLs (S1–S3, S5) track the newest published spec revision as of 2026-11-30 and may shift in future releases.

## Independent review

- Reviewer: independent-red-team-reviewer
- Verdict: pass
- Checked at: 2026-11-30

Second-round independent red-team verification returns pass. All material issues flagged in round 1 have been resolved: C4 and sources S4/S5 now accurately separate the version-pinned 2025-03-26 introduction of Streamable HTTP (optional Mcp-Session-Id across 2025-03-26–2025-11-25) from the 2026-07-28 stateless transition (SEP-2567/SEP-2575) removing protocol-level sessions; C1–C3 precisely align with MCP's RFC 2119 keywords (SHOULD for implementor safeguards and human-in-the-loop, MUST for untrusted tool annotations, OPTIONAL for HTTP OAuth 2.1, SHOULD NOT for stdio); unknowns now reflect the shipped 2025-11-25 authorization features; and limitations clearly bound C1/C5 against MCP Apps iframe sandboxing and advisory MCP Roots.
