"""Standalone, zero-dependency local research verification CLI.

Run with:
    python3 scripts/verify.py extract draft.md -o verify-report.json
    python3 scripts/verify.py init report.json
    python3 scripts/verify.py check report.json [--fix] [--strict] [--check-links] [--json]
    python3 scripts/verify.py render report.json --format md|html|pr-comment|badge [--output out.html]
"""
import argparse
import html
import json
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen

REPO_URL = 'https://github.com/mbabby/arc-verify'
MD_LINK_RE = re.compile(r'\[([^\]]+)\]\((https?://[^\s)]+)\)')
BARE_URL_RE = re.compile(r'(?<!\()(?P<url>https?://[^\s<>)\]]+)')
CLAIM_SIGNAL_RE = re.compile(
    r'(\b\d+(?:\.\d+)?%?\b|\b20[2-3]\d\b|\b(?:must|should|never|always|default|defaults|deprecated|removed|requires|supports|only|enforces)\b)',
    re.IGNORECASE,
)


def _today():
    return datetime.now(timezone.utc).strftime('%Y-%m-%d')


def _is_valid_url(value):
    if not isinstance(value, str) or not value.strip():
        return False
    parsed = urlparse(value.strip())
    return parsed.scheme in {'http', 'https'} and bool(parsed.hostname) and not parsed.username


def template(title='Untitled research verification'):
    today = _today()
    return {
        'title': title,
        'summary': 'One-paragraph summary of what was investigated and the core conclusion.',
        'as_of': today,
        'method': 'Describe how primary sources were gathered and how independent verification was run.',
        'claims': [
            {
                'id': 'C1',
                'kind': 'fact',
                'text': 'Replace with a concrete, falsifiable factual claim backed by a primary source.',
                'source_ids': ['S1'],
            },
            {
                'id': 'C2',
                'kind': 'inference',
                'text': 'Replace with an analytical inference derived from the facts above.',
                'source_ids': ['S1'],
            },
        ],
        'sources': [
            {
                'id': 'S1',
                'title': 'Primary source title',
                'url': 'https://example.com/primary-source',
                'accessed_at': today,
                'published_at': None,
                'supports': ['C1', 'C2'],
                'note': 'Exact quote, section, or commit hash supporting the linked claims.',
            }
        ],
        'unknowns': ['List unresolved questions, missing data, or conflicting evidence here.'],
        'limitations': ['List scope boundaries, sample limits, or time-sensitivity caveats here.'],
        'review': {
            'reviewer': '',
            'verdict': 'pending',
            'checked_at': '',
            'notes': 'Filled in by an independent review session after checking primary sources and counterexamples.',
            'catches': [],
        },
    }


def extract_from_markdown(markdown_text, title=None, max_claims=10):
    """Extract candidate claims and primary sources from a Markdown draft."""
    today = _today()
    lines = markdown_text.splitlines()
    in_fence = False
    detected_title = title
    url_to_source = {}
    sources = []
    claims = []

    def ensure_source(url, label=None):
        clean_url = url.rstrip('.,;:')
        if not _is_valid_url(clean_url):
            return None
        if clean_url not in url_to_source:
            sid = f'S{len(sources) + 1}'
            src = {
                'id': sid,
                'title': (label or urlparse(clean_url).netloc or clean_url).strip(),
                'url': clean_url,
                'accessed_at': '',
                'published_at': None,
                'supports': [],
                'note': 'UNVERIFIED — open this primary source, record exact section/quote, and fill accessed_at (YYYY-MM-DD).',
            }
            url_to_source[clean_url] = src
            sources.append(src)
        return url_to_source[clean_url]['id']

    for lineno, raw in enumerate(lines, start=1):
        stripped = raw.strip()
        if stripped.startswith('```') or stripped.startswith('~~~'):
            in_fence = not in_fence
            continue
        if in_fence or not stripped:
            continue
        if stripped.startswith('# ') and not detected_title:
            detected_title = stripped[2:].strip()
            continue
        if stripped.startswith('#'):
            continue

        line_sids = []
        for label, url in MD_LINK_RE.findall(stripped):
            sid = ensure_source(url, label)
            if sid and sid not in line_sids:
                line_sids.append(sid)
        without_md = MD_LINK_RE.sub(r'\1', stripped)
        for match in BARE_URL_RE.finditer(without_md):
            sid = ensure_source(match.group('url'))
            if sid and sid not in line_sids:
                line_sids.append(sid)

        cleaned = re.sub(r'^[-*+]\s+|^\d+\.\s+|^>\s+', '', without_md).strip()
        if len(cleaned) < 20:
            continue
        if len(claims) < max_claims and (line_sids or CLAIM_SIGNAL_RE.search(cleaned)):
            cid = f'C{len(claims) + 1}'
            claims.append({
                'id': cid,
                'kind': 'inference',
                'text': cleaned,
                'source_ids': line_sids,
                'line_ref': f'L{lineno}',
            })
            for sid in line_sids:
                for src in sources:
                    if src['id'] == sid and cid not in src['supports']:
                        src['supports'].append(cid)

    if not claims:
        return template(detected_title or 'Extracted research verification')

    # Drop any sources that ended up unused by extracted claims so check passes cleanly
    used_sids = {sid for c in claims for sid in c['source_ids']}
    sources = [s for s in sources if s['id'] in used_sids]

    return {
        'title': detected_title or 'Extracted research verification',
        'summary': 'Auto-extracted candidate claims and sources from Markdown draft. Review kinds (fact vs inference) and run an independent red-team pass.',
        'as_of': today,
        'method': 'Extracted candidate claims and URLs from draft Markdown with arc-verify extract; pending independent red-team verification.',
        'claims': claims,
        'sources': sources,
        'unknowns': ['Pending independent red-team audit of extracted claims and primary sources.'],
        'limitations': ['Automated extraction identifies heuristic candidate claims only; human/agent scoping is required.'],
        'review': {
            'reviewer': '',
            'verdict': 'pending',
            'checked_at': '',
            'notes': '',
            'catches': [],
        },
    }


def fix_bidirectional_links(report):
    """Synchronize sources[].supports from claims[].source_ids in-place. Returns number of updated sources."""
    if not isinstance(report, dict):
        return 0
    claims = report.get('claims')
    sources = report.get('sources')
    if not isinstance(claims, list) or not isinstance(sources, list):
        return 0
    expected = {}
    for claim in claims:
        if not isinstance(claim, dict):
            continue
        cid = claim.get('id')
        sids = claim.get('source_ids')
        if isinstance(cid, str) and cid.strip() and isinstance(sids, list):
            for sid in sids:
                if isinstance(sid, str) and sid.strip():
                    bucket = expected.setdefault(sid, [])
                    if cid not in bucket:
                        bucket.append(cid)
    changed = 0
    for src in sources:
        if not isinstance(src, dict):
            continue
        sid = src.get('id')
        if not isinstance(sid, str) or not sid.strip():
            continue
        new_supports = expected.get(sid, [])
        if src.get('supports') != new_supports:
            src['supports'] = new_supports
            changed += 1
    return changed


def validate_local_report(report, strict=False):
    """Return a list of structured field-level validation errors."""
    errors = []

    def add(field, message):
        errors.append({'field': field, 'message': message})

    if not isinstance(report, dict):
        add('$', 'Report root must be a JSON object')
        return errors

    for key in ('title', 'as_of'):
        val = report.get(key)
        if not isinstance(val, str) or not val.strip():
            add(key, f'Required non-empty string field "{key}" is missing or invalid')

    for key in ('summary', 'method'):
        if key in report and report[key] is not None:
            if not isinstance(report[key], str) or not report[key].strip():
                add(key, f'Optional field "{key}" must be a non-empty string when present')

    for key in ('unknowns', 'limitations'):
        val = report.get(key)
        if not isinstance(val, list) or not all(isinstance(x, str) and x.strip() for x in val):
            add(key, f'Field "{key}" must be a list of non-empty strings')

    raw_sources = report.get('sources')
    raw_claims = report.get('claims')
    if not isinstance(raw_sources, list):
        add('sources', 'Field "sources" must be a list')
        raw_sources = []
    if not isinstance(raw_claims, list) or not raw_claims:
        add('claims', 'Field "claims" must be a non-empty list')
        raw_claims = [] if not isinstance(raw_claims, list) else raw_claims

    sources = {}
    for idx, src in enumerate(raw_sources):
        prefix = f'sources[{idx}]'
        if not isinstance(src, dict):
            add(prefix, 'Source entry must be an object')
            continue
        sid = src.get('id')
        if not isinstance(sid, str) or not sid.strip():
            add(f'{prefix}.id', 'Source must have a non-empty string id')
            continue
        if sid in sources:
            add(f'{prefix}.id', f'Duplicate source id "{sid}"')
            continue
        sources[sid] = src

        if not _is_valid_url(src.get('url')):
            add(f'sources.{sid}.url', 'Source url must be a valid http/https URL without credentials')
        for key in ('title', 'accessed_at'):
            val = src.get(key)
            if not isinstance(val, str) or not val.strip():
                add(f'sources.{sid}.{key}', f'Source "{sid}" requires non-empty string "{key}"')
        pub = src.get('published_at')
        if pub is not None and (not isinstance(pub, str) or not pub.strip()):
            add(f'sources.{sid}.published_at', f'Source "{sid}" published_at must be null or a non-empty string')
        if not isinstance(src.get('note'), str):
            add(f'sources.{sid}.note', f'Source "{sid}" note must be a string')
        supports = src.get('supports')
        if not isinstance(supports, list) or not supports or not all(isinstance(c, str) and c.strip() for c in supports):
            add(f'sources.{sid}.supports', f'Source "{sid}" must list at least one supported claim id (hint: run check --fix)')

    claims = {}
    for idx, claim in enumerate(raw_claims):
        prefix = f'claims[{idx}]'
        if not isinstance(claim, dict):
            add(prefix, 'Claim entry must be an object')
            continue
        cid = claim.get('id')
        if not isinstance(cid, str) or not cid.strip():
            add(f'{prefix}.id', 'Claim must have a non-empty string id')
            continue
        if cid in claims:
            add(f'{prefix}.id', f'Duplicate claim id "{cid}"')
            continue
        claims[cid] = claim

        kind = claim.get('kind')
        if kind not in {'fact', 'inference'}:
            add(f'claims.{cid}.kind', f'Claim "{cid}" kind must be "fact" or "inference"')
        text = claim.get('text')
        if not isinstance(text, str) or not text.strip():
            add(f'claims.{cid}.text', f'Claim "{cid}" requires non-empty text')
        source_ids = claim.get('source_ids')
        if not isinstance(source_ids, list) or not all(isinstance(s, str) and s.strip() for s in source_ids):
            add(f'claims.{cid}.source_ids', f'Claim "{cid}" source_ids must be a list of source ids')
            source_ids = []
        else:
            for sid in source_ids:
                if sid not in sources:
                    add(f'claims.{cid}.source_ids', f'Claim "{cid}" references unknown source "{sid}"')
            if kind == 'fact' and not source_ids:
                add(f'claims.{cid}.source_ids', f'Fact claim "{cid}" must cite at least one primary source')

    for sid, src in sources.items():
        supports = src.get('supports')
        if not isinstance(supports, list):
            continue
        for cid in supports:
            if not isinstance(cid, str) or cid not in claims:
                add(f'sources.{sid}.supports', f'Source "{sid}" references unknown claim "{cid}"')
                continue
            claim_sources = claims[cid].get('source_ids')
            if isinstance(claim_sources, list) and sid not in claim_sources:
                add(
                    f'sources.{sid}.supports',
                    f'Bidirectional mismatch: source "{sid}" lists claim "{cid}", but claim "{cid}" does not cite "{sid}" (hint: run check --fix)',
                )
    for cid, claim in claims.items():
        claim_sources = claim.get('source_ids')
        if not isinstance(claim_sources, list):
            continue
        for sid in claim_sources:
            if sid in sources:
                supports = sources[sid].get('supports')
                if isinstance(supports, list) and cid not in supports:
                    add(
                        f'claims.{cid}.source_ids',
                        f'Bidirectional mismatch: claim "{cid}" cites source "{sid}", but source "{sid}" does not list "{cid}" in supports (hint: run check --fix)',
                    )

    review = report.get('review')
    if isinstance(review, dict) and 'catches' in review and review['catches'] is not None:
        catches = review['catches']
        if not isinstance(catches, list):
            add('review.catches', 'Field "review.catches" must be a list when present')
        else:
            for idx, item in enumerate(catches):
                if not isinstance(item, dict):
                    add(f'review.catches[{idx}]', 'Catch entry must be an object with draft, caught, and fix')
                    continue
                for key in ('draft', 'caught', 'fix'):
                    val = item.get(key)
                    if not isinstance(val, str) or not val.strip():
                        add(f'review.catches[{idx}].{key}', f'Catch entry requires non-empty "{key}"')

    if strict:
        if not isinstance(review, dict):
            add('review', 'Strict mode requires a "review" object from an independent verification pass')
        else:
            for key in ('reviewer', 'checked_at', 'notes'):
                val = review.get(key)
                if not isinstance(val, str) or not val.strip():
                    add(f'review.{key}', f'Strict mode requires non-empty "review.{key}"')
            verdict = review.get('verdict')
            if verdict != 'pass':
                add('review.verdict', f'Strict mode requires review.verdict == "pass" (got "{verdict}")')
    elif review is not None and not isinstance(review, dict):
        add('review', 'Field "review" must be an object when present')

    return errors


def check_source_links(report, timeout=10.0):
    """Actively probe each source URL (HEAD with GET fallback) and return structured errors for unreachable/4xx/5xx links."""
    errors = []
    if not isinstance(report, dict) or not isinstance(report.get('sources'), list):
        return errors
    headers = {'User-Agent': 'arc-verify/0.2 (+https://github.com/mbabby/arc-verify)'}
    for src in report['sources']:
        if not isinstance(src, dict):
            continue
        sid = src.get('id') or '?'
        url = src.get('url')
        if not _is_valid_url(url):
            continue
        last_error = None
        for method in ('HEAD', 'GET'):
            req = Request(url, headers=headers, method=method)
            try:
                with urlopen(req, timeout=timeout) as resp:
                    status = getattr(resp, 'status', 200)
                    if status >= 400:
                        last_error = f'Source "{sid}" returned HTTP {status} for {url}'
                    else:
                        last_error = None
                        break
            except HTTPError as exc:
                if method == 'HEAD' and exc.code in (403, 405, 501):
                    continue
                last_error = f'Source "{sid}" returned HTTP {exc.code} for {url}'
                break
            except (URLError, TimeoutError, OSError) as exc:
                reason = getattr(exc, 'reason', exc)
                last_error = f'Source "{sid}" unreachable ({reason}) for {url}'
                break
        if last_error:
            errors.append({'field': f'sources.{sid}.url', 'message': last_error})
    return errors


def _catches(report):
    review = report.get('review')
    if isinstance(review, dict) and isinstance(review.get('catches'), list):
        return [c for c in review['catches'] if isinstance(c, dict)]
    return []


def render_badge(report):
    claims_n = len(report.get('claims', []))
    sources_n = len(report.get('sources', []))
    catches_n = len(_catches(report))
    verdict = (report.get('review') or {}).get('verdict', 'pending') if isinstance(report.get('review'), dict) else 'pending'
    color = '0f766e' if verdict == 'pass' else 'b45309'
    suffix = f'{claims_n} claims · {sources_n} sources'
    if catches_n:
        suffix += f' · {catches_n} red-team catches'
    badge_url = f'https://img.shields.io/badge/ARC_Verify-{quote(suffix, safe="")}-{color}'
    return f'[![ARC Verify]({badge_url})]({REPO_URL})\n'


def render_pr_comment(report, footer=True):
    claims = report['claims']
    sources = report['sources']
    catches = _catches(report)
    review = report.get('review') or {}
    verdict = review.get('verdict') or 'pending'
    icon = '✅' if verdict == 'pass' else '⚠️'
    lines = [
        f'### {icon} ARC Verify Audit: {report["title"]}',
        '',
        f'**Status**: `{verdict}` · **Claims**: {len(claims)} · **Primary sources**: {len(sources)} · **Red-team catches**: {len(catches)} · **As of**: {report["as_of"]}',
        '',
    ]
    if catches:
        lines += [
            '#### Red-team catches (Before → After)',
            '',
            '| AI Draft Assumption | What Independent Review Caught | Verified Fix |',
            '| --- | --- | --- |',
        ]
        for item in catches:
            d = item['draft'].replace('|', '\\|')
            c = item['caught'].replace('|', '\\|')
            f = item['fix'].replace('|', '\\|')
            lines.append(f'| {d} | {c} | {f} |')
        lines.append('')
    lines += [
        '<details>',
        f'<summary>Inspect all {len(claims)} claims, {len(sources)} primary sources, and unknowns</summary>',
        '',
        '| ID | Kind | Claim | Sources |',
        '| --- | --- | --- | --- |',
    ]
    for claim in claims:
        text = claim['text'].replace('|', '\\|')
        cites = ', '.join(claim['source_ids']) or '—'
        lines.append(f'| {claim["id"]} | `{claim["kind"]}` | {text} | {cites} |')
    lines += ['', '**Unknowns**:'] + [f'- {u}' for u in report['unknowns']]
    lines += ['', '</details>']
    if footer:
        lines += ['', f'---', f'*Audited with [ARC Verify]({REPO_URL}) — zero-dependency local claim-evidence verification.*']
    return '\n'.join(lines).rstrip() + '\n'


def render_markdown(report, footer=True):
    lines = ['# ' + report['title'], '']
    if report.get('summary'):
        lines += [report['summary'], '']
    lines += [f'Evidence as of: {report["as_of"]}']
    catches = _catches(report)
    if catches:
        lines += ['', '## Red-team catches (Before → After)', '']
        for idx, item in enumerate(catches, start=1):
            lines += [
                f'### Catch #{idx}',
                f'- **Before (AI Draft)**: {item["draft"]}',
                f'- **Red-Team Caught**: {item["caught"]}',
                f'- **After (Verified)**: {item["fix"]}',
                '',
            ]
    lines += ['', '## Findings']
    for claim in report['claims']:
        kind = 'Fact' if claim['kind'] == 'fact' else 'Inference'
        cites = ', '.join(claim['source_ids']) if claim['source_ids'] else 'None'
        lines += ['', f'### {claim["id"]} · {kind}', '', claim['text'], '', f'Sources: {cites}']
    lines += ['', '## Sources']
    for src in report['sources']:
        pub = f' · Published {src["published_at"]}' if src.get('published_at') else ''
        note = f' {src["note"]}' if src.get('note') else ''
        lines += ['', f'- [{src["id"]}] [{src["title"]}]({src["url"]}) (Accessed {src["accessed_at"]}{pub}).{note}']
    if report.get('method'):
        lines += ['', '## Method', '', report['method']]
    lines += ['', '## Unknowns and disagreements', ''] + [f'- {item}' for item in report['unknowns']]
    lines += ['', '## Limitations', ''] + [f'- {item}' for item in report['limitations']]
    review = report.get('review')
    if isinstance(review, dict) and any(review.get(k) for k in ('reviewer', 'verdict', 'notes')):
        lines += [
            '',
            '## Independent review',
            '',
            f'- Reviewer: {review.get("reviewer") or "Unassigned"}',
            f'- Verdict: {review.get("verdict") or "pending"}',
            f'- Checked at: {review.get("checked_at") or "Not recorded"}',
            '',
            review.get('notes') or '',
        ]
    if footer:
        lines += ['', '---', f'Audited with [ARC Verify]({REPO_URL}) — zero-dependency local claim-evidence verification.']
    return '\n'.join(lines).rstrip() + '\n'


def render_html(report, footer=True):
    esc = lambda v: html.escape(str(v), quote=True)
    catches = _catches(report)
    catches_html = ''
    if catches:
        cards = []
        for idx, item in enumerate(catches, start=1):
            cards.append(
                f'<div class="catch-card">'
                f'<span class="tag catch">RED-TEAM CATCH #{idx}</span>'
                f'<p><strong>Before (AI Draft):</strong> {esc(item["draft"])}</p>'
                f'<p><strong>Caught:</strong> {esc(item["caught"])}</p>'
                f'<p><strong>After (Verified):</strong> {esc(item["fix"])}</p>'
                f'</div>'
            )
        catches_html = '<section class="catches"><h2>Red-team catches (Before → After)</h2>' + ''.join(cards) + '</section>'
    claims_html = []
    for claim in report['claims']:
        kind_label = 'Fact' if claim['kind'] == 'fact' else 'Inference'
        kind_cls = 'fact' if claim['kind'] == 'fact' else 'inference'
        links = ' '.join(f'<a href="#source-{esc(s)}">[{esc(s)}]</a>' for s in claim['source_ids'])
        claims_html.append(
            f'<section class="claim" id="{esc(claim["id"])}">'
            f'<span class="tag {kind_cls}">{kind_label} · {esc(claim["id"])}</span>'
            f'<p>{esc(claim["text"])}</p>'
            f'<div class="cites">{links}</div>'
            f'</section>'
        )
    sources_html = []
    for src in report['sources']:
        pub = esc(src.get('published_at') or 'Not specified')
        sources_html.append(
            f'<li id="source-{esc(src["id"])}">'
            f'<strong>[{esc(src["id"])}]</strong> '
            f'<a href="{esc(src["url"])}" rel="noreferrer nofollow">{esc(src["title"])} ↗</a>'
            f'<p>{esc(src.get("note") or "")}</p>'
            f'<span class="meta">Accessed {esc(src["accessed_at"])} · Published {pub}</span>'
            f'</li>'
        )
    unknowns_html = ''.join(f'<li>{esc(x)}</li>' for x in report['unknowns'])
    limits_html = ''.join(f'<li>{esc(x)}</li>' for x in report['limitations'])
    summary_html = f'<p class="summary">{esc(report["summary"])}</p>' if report.get('summary') else ''
    method_html = f'<h2>Method</h2><p>{esc(report["method"])}</p>' if report.get('method') else ''
    review = report.get('review')
    review_html = ''
    if isinstance(review, dict) and any(review.get(k) for k in ('reviewer', 'verdict', 'notes')):
        review_html = (
            '<h2>Independent review</h2>'
            f'<p class="meta">Reviewer: {esc(review.get("reviewer") or "Unassigned")} · '
            f'Verdict: <strong>{esc(review.get("verdict") or "pending")}</strong> · '
            f'Checked: {esc(review.get("checked_at") or "Not recorded")}</p>'
            f'<p>{esc(review.get("notes") or "")}</p>'
        )
    og_desc = f'{len(report["claims"])} claims verified · {len(report["sources"])} primary sources'
    if catches:
        og_desc += f' · {len(catches)} red-team catches'
    footer_html = (
        f'<footer>Audited with <a href="{REPO_URL}" rel="noreferrer">ARC Verify</a> · Every factual claim is bound to a primary source.</footer>'
        if footer else ''
    )
    return f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(report['title'])} · ARC Verify</title>
<meta name="description" content="{esc(og_desc)}">
<meta property="og:title" content="{esc(report['title'])}">
<meta property="og:description" content="{esc(og_desc)}">
<style>
  :root {{ --bg:#fafaf9; --fg:#1c1917; --muted:#57534e; --line:#e7e5e4; --accent:#0f766e; --inf:#7c2d12; --warn:#991b1b; }}
  body {{ font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; background:var(--bg); color:var(--fg); line-height:1.65; max-width:780px; margin:40px auto; padding:0 20px; }}
  h1 {{ font-size:1.9rem; line-height:1.2; margin-bottom:.5rem; }}
  h2 {{ margin-top:2.2rem; padding-bottom:.35rem; border-bottom:1px solid var(--line); font-size:1.15rem; }}
  .summary {{ font-size:1.05rem; color:var(--muted); }}
  .meta {{ font-size:.86rem; color:var(--muted); }}
  .claim, .catch-card {{ border:1px solid var(--line); background:#fff; border-radius:8px; padding:14px 16px; margin:12px 0; }}
  .catch-card {{ border-left:4px solid var(--warn); background:#fffbeb; }}
  .tag {{ display:inline-block; font-size:.75rem; font-weight:600; padding:2px 8px; border-radius:999px; letter-spacing:.02em; }}
  .tag.fact {{ background:#ccfbf1; color:var(--accent); }}
  .tag.inference {{ background:#ffedd5; color:var(--inf); }}
  .tag.catch {{ background:#fee2e2; color:var(--warn); }}
  .cites a {{ font-size:.85rem; color:var(--accent); text-decoration:none; margin-right:6px; }}
  ol.sources {{ padding-left:1.2rem; }}
  ol.sources li {{ margin:12px 0; }}
  footer {{ margin-top:3rem; padding-top:1rem; border-top:1px solid var(--line); font-size:.82rem; color:var(--muted); }}
  footer a {{ color:var(--accent); text-decoration:none; }}
</style>
</head>
<body>
  <header>
    <p class="meta">ARC VERIFIED REPORT · Evidence as of {esc(report['as_of'])}</p>
    <h1>{esc(report['title'])}</h1>
    {summary_html}
  </header>
  <main>
    {catches_html}
    <h2>Findings</h2>
    {''.join(claims_html)}
    <h2>Sources</h2>
    <ol class="sources">{''.join(sources_html)}</ol>
    {method_html}
    <h2>Unknowns and disagreements</h2>
    <ul>{unknowns_html}</ul>
    <h2>Limitations</h2>
    <ul>{limits_html}</ul>
    {review_html}
  </main>
  {footer_html}
</body>
</html>
'''


def _parse_max_age_days(spec):
    if spec is None:
        return None
    raw = str(spec).strip().lower()
    if raw.endswith('d'):
        raw = raw[:-1]
    if not raw.isdigit() or int(raw) <= 0:
        raise ValueError(f'Invalid --max-age value "{spec}" (expected positive integer days, e.g. 90d)')
    return int(raw)


def check_evidence_age(report, max_age_days, reference_date=None):
    """Flag as_of or source accessed_at dates older than max_age_days."""
    errors = []
    if not isinstance(report, dict) or max_age_days is None:
        return errors
    today = reference_date or datetime.now(timezone.utc).date()

    def check_date(field, value):
        if not isinstance(value, str) or not value.strip():
            return
        try:
            parsed = date.fromisoformat(value.strip()[:10])
        except ValueError:
            errors.append({'field': field, 'message': f'Cannot parse ISO date "{value}" for --max-age check'})
            return
        age = (today - parsed).days
        if age > max_age_days:
            errors.append({'field': field, 'message': f'Stale evidence: "{value}" is {age} days old (max allowed: {max_age_days}d)'})

    check_date('as_of', report.get('as_of'))
    for src in report.get('sources') or []:
        if isinstance(src, dict) and isinstance(src.get('id'), str):
            check_date(f'sources.{src["id"]}.accessed_at', src.get('accessed_at'))
    return errors


def annotate_draft(markdown_text, report):
    """Produce a line-indexed revision checklist mapping verification findings back to draft.md."""
    lines_in = markdown_text.splitlines()
    sources = {s['id']: s for s in (report.get('sources') or []) if isinstance(s, dict) and s.get('id')}
    review = report.get('review') if isinstance(report.get('review'), dict) else {}
    verdict = review.get('verdict') or 'pending'
    catches = _catches(report)

    out = [
        f'# Draft Revision Checklist: {report.get("title") or "Untitled"}',
        '',
        f'- Review verdict: `{verdict}` · As of: `{report.get("as_of") or "unset"}`',
        '',
    ]
    if catches:
        out += ['## Priority fixes (Red-team catches)', '']
        for idx, item in enumerate(catches, start=1):
            out += [
                f'{idx}. **[RED-TEAM CATCH]**',
                f'   - Before: {item["draft"]}',
                f'   - Caught: {item["caught"]}',
                f'   - Replace with: {item["fix"]}',
            ]
        out.append('')

    out += ['## Line-by-line claim audit', '']
    for claim in report.get('claims') or []:
        if not isinstance(claim, dict):
            continue
        cid = claim.get('id', '?')
        kind = claim.get('kind', 'inference')
        sids = claim.get('source_ids') or []
        line_ref = claim.get('line_ref') or ''
        missing_dates = [sid for sid in sids if sid in sources and not (sources[sid].get('accessed_at') or '').strip()]
        if kind == 'fact' and sids and not missing_dates and verdict == 'pass':
            tag = '[PASS]'
            hint = f'Backed by {", ".join(sids)}.'
        elif not sids:
            tag = '[NEED_SOURCE]' if kind == 'fact' else '[INFERENCE]'
            hint = 'Add a verified primary source URL or explicitly phrase as an analytical inference/unknown.'
        elif missing_dates:
            tag = '[UNVERIFIED_SOURCE]'
            hint = f'Open {", ".join(missing_dates)} to verify content and fill accessed_at (YYYY-MM-DD).'
        else:
            tag = '[PENDING_REVIEW]'
            hint = f'Run isolated red-team review against {", ".join(sids)} before publishing.'

        loc = f' ({line_ref})' if line_ref else ''
        out.append(f'- **{tag} {cid}{loc}**: {claim.get("text", "")}')
        if line_ref.startswith('L') and line_ref[1:].isdigit():
            idx = int(line_ref[1:]) - 1
            if 0 <= idx < len(lines_in):
                out.append(f'  - Draft line `{line_ref}`: `{lines_in[idx].strip()[:140]}`')
        out.append(f'  - Action: {hint}')

    unknowns = report.get('unknowns') or []
    if unknowns:
        out += ['', '## Disclose before publishing (Unknowns)', ''] + [f'- {u}' for u in unknowns]
    return '\n'.join(out).rstrip() + '\n'


def _load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except FileNotFoundError:
        raise ValueError(f'File not found: {path}')
    except json.JSONDecodeError as exc:
        raise ValueError(f'Invalid JSON in {path}: line {exc.lineno}, col {exc.colno}: {exc.msg}')


def parser():
    p = argparse.ArgumentParser(description='Standalone local verification CLI for claim-evidence research reports.')
    sub = p.add_subparsers(dest='command', required=True)

    p_init = sub.add_parser('init', help='Create a minimal local verification report skeleton')
    p_init.add_argument('path', help='Target JSON file path')
    p_init.add_argument('--title', default='Untitled research verification')
    p_init.add_argument('--force', action='store_true', help='Overwrite existing file')

    p_ext = sub.add_parser('extract', help='Extract candidate claims and primary sources from a Markdown draft')
    p_ext.add_argument('draft', help='Input Markdown draft path')
    p_ext.add_argument('-o', '--output', required=True, help='Output verification JSON path')
    p_ext.add_argument('--title', help='Override extracted title')
    p_ext.add_argument('--max-claims', type=int, default=10, help='Maximum candidate claims to extract (default: 10)')
    p_ext.add_argument('--force', action='store_true', help='Overwrite existing output file')

    p_check = sub.add_parser('check', help='Validate claim-evidence bindings and source integrity')
    p_check.add_argument('path', help='Report JSON file path')
    p_check.add_argument('--fix', action='store_true', help='Auto-sync sources[].supports from claims[].source_ids before validating')
    p_check.add_argument('--strict', action='store_true', help='Require a passing independent review block')
    p_check.add_argument('--check-links', action='store_true', help='Probe source URLs over HTTP to catch dead or 404 links')
    p_check.add_argument('--link-timeout', type=float, default=10.0, help='Per-URL HTTP timeout in seconds (default: 10)')
    p_check.add_argument('--max-age', help='Fail if as_of or source accessed_at is older than N days (e.g. 90d)')
    p_check.add_argument('--json', action='store_true', dest='as_json', help='Emit machine-readable JSON result')

    p_ann = sub.add_parser('annotate', help='Generate a line-by-line revision checklist mapping findings back to a Markdown draft')
    p_ann.add_argument('draft', help='Original Markdown draft path')
    p_ann.add_argument('report', help='Verification JSON path')
    p_ann.add_argument('-o', '--output', help='Write checklist to file instead of stdout')

    p_render = sub.add_parser('render', help='Validate and render a report to Markdown, HTML, PR comment, or badge')
    p_render.add_argument('path', help='Report JSON file path')
    p_render.add_argument('--format', choices=['md', 'html', 'pr-comment', 'badge'], default='md')
    p_render.add_argument('--output', help='Write output to file instead of stdout')
    p_render.add_argument('--strict', action='store_true', help='Require passing independent review before rendering')
    p_render.add_argument('--no-footer', action='store_true', help='Omit the ARC Verify attribution footer')
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command == 'init':
            target = Path(args.path)
            if target.exists() and not args.force:
                raise ValueError(f'File already exists: {target} (use --force to overwrite)')
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(template(args.title), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            print(f'Created verification template → {target}')
            return 0

        if args.command == 'extract':
            draft_path = Path(args.draft)
            if not draft_path.is_file():
                raise ValueError(f'Draft file not found: {draft_path}')
            target = Path(args.output)
            if target.exists() and not args.force:
                raise ValueError(f'File already exists: {target} (use --force to overwrite)')
            doc = extract_from_markdown(draft_path.read_text(encoding='utf-8'), title=args.title, max_claims=args.max_claims)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            print(f'Extracted {len(doc["claims"])} claims and {len(doc["sources"])} sources → {target}')
            return 0

        if args.command == 'annotate':
            draft_path = Path(args.draft)
            if not draft_path.is_file():
                raise ValueError(f'Draft file not found: {draft_path}')
            report = _load_json(args.report)
            checklist = annotate_draft(draft_path.read_text(encoding='utf-8'), report)
            if args.output:
                out = Path(args.output)
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text(checklist, encoding='utf-8')
                print(f'Wrote revision checklist → {out}')
            else:
                sys.stdout.write(checklist)
            return 0

        report = _load_json(args.path)
        fixed_count = 0
        if args.command == 'check' and args.fix:
            fixed_count = fix_bidirectional_links(report)
            if fixed_count:
                Path(args.path).write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

        errors = validate_local_report(report, strict=args.strict)
        if args.command == 'check' and args.max_age:
            errors.extend(check_evidence_age(report, _parse_max_age_days(args.max_age)))
        if args.command == 'check' and args.check_links and not errors:
            errors.extend(check_source_links(report, timeout=args.link_timeout))

        if args.command == 'check':
            payload = {
                'valid': not errors,
                'strict': args.strict,
                'fixed_sources': fixed_count,
                'claims': len(report.get('claims', [])) if isinstance(report, dict) and isinstance(report.get('claims'), list) else 0,
                'sources': len(report.get('sources', [])) if isinstance(report, dict) and isinstance(report.get('sources'), list) else 0,
                'errors': errors,
            }
            if args.as_json:
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            elif not errors:
                fix_note = f', fixed={fixed_count}' if fixed_count else ''
                scope_note = 'schema & review-record check (format/metadata only; does not prove factual truth or reviewer independence)' if args.strict else 'schema check'
                print(f'OK: {args.path} passed {scope_note} ({payload["claims"]} claims, {payload["sources"]} sources, strict={args.strict}{fix_note})')
            else:
                print(f'FAIL: {args.path} has {len(errors)} verification error(s):', file=sys.stderr)
                for err in errors:
                    print(f'  - [{err["field"]}] {err["message"]}', file=sys.stderr)
            return 0 if not errors else 1

        if args.command == 'render':
            if errors:
                print(f'FAIL: cannot render {args.path} until {len(errors)} verification error(s) are fixed:', file=sys.stderr)
                for err in errors:
                    print(f'  - [{err["field"]}] {err["message"]}', file=sys.stderr)
                return 1
            include_footer = not args.no_footer
            if args.format == 'md':
                rendered = render_markdown(report, footer=include_footer)
            elif args.format == 'html':
                rendered = render_html(report, footer=include_footer)
            elif args.format == 'pr-comment':
                rendered = render_pr_comment(report, footer=include_footer)
            else:
                rendered = render_badge(report)
            if args.output:
                out = Path(args.output)
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text(rendered, encoding='utf-8')
                print(f'Rendered {args.format} → {out}')
            else:
                sys.stdout.write(rendered)
            return 0
    except (ValueError, OSError) as exc:
        print(f'arc.verify: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
