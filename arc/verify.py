"""Standalone, zero-dependency local research verification CLI.

Run with:
    python3 -m arc.verify init report.json
    python3 -m arc.verify check report.json [--strict] [--json]
    python3 -m arc.verify render report.json --format md|html [--output out.html]
"""
import argparse
import html
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen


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
        },
    }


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
            add(f'sources.{sid}.supports', f'Source "{sid}" must list at least one supported claim id')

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
                    f'Bidirectional mismatch: source "{sid}" lists claim "{cid}", but claim "{cid}" does not cite "{sid}"',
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
                        f'Bidirectional mismatch: claim "{cid}" cites source "{sid}", but source "{sid}" does not list "{cid}" in supports',
                    )

    review = report.get('review')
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


def render_markdown(report):
    lines = ['# ' + report['title'], '']
    if report.get('summary'):
        lines += [report['summary'], '']
    lines += [f'Evidence as of: {report["as_of"]}', '', '## Findings']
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
    return '\n'.join(lines).rstrip() + '\n'


def render_html(report):
    esc = lambda v: html.escape(str(v), quote=True)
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
    return f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(report['title'])} · ARC Verified Report</title>
<style>
  :root {{ --bg:#fafaf9; --fg:#1c1917; --muted:#57534e; --line:#e7e5e4; --accent:#0f766e; --inf:#7c2d12; }}
  body {{ font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; background:var(--bg); color:var(--fg); line-height:1.65; max-width:780px; margin:40px auto; padding:0 20px; }}
  h1 {{ font-size:1.9rem; line-height:1.2; margin-bottom:.5rem; }}
  h2 {{ margin-top:2.2rem; padding-bottom:.35rem; border-bottom:1px solid var(--line); font-size:1.15rem; }}
  .summary {{ font-size:1.05rem; color:var(--muted); }}
  .meta {{ font-size:.86rem; color:var(--muted); }}
  .claim {{ border:1px solid var(--line); background:#fff; border-radius:8px; padding:14px 16px; margin:12px 0; }}
  .tag {{ display:inline-block; font-size:.75rem; font-weight:600; padding:2px 8px; border-radius:999px; letter-spacing:.02em; }}
  .tag.fact {{ background:#ccfbf1; color:var(--accent); }}
  .tag.inference {{ background:#ffedd5; color:var(--inf); }}
  .cites a {{ font-size:.85rem; color:var(--accent); text-decoration:none; margin-right:6px; }}
  ol.sources {{ padding-left:1.2rem; }}
  ol.sources li {{ margin:12px 0; }}
  footer {{ margin-top:3rem; padding-top:1rem; border-top:1px solid var(--line); font-size:.82rem; color:var(--muted); }}
</style>
</head>
<body>
  <header>
    <p class="meta">ARC VERIFIED REPORT · Evidence as of {esc(report['as_of'])}</p>
    <h1>{esc(report['title'])}</h1>
    {summary_html}
  </header>
  <main>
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
  <footer>Generated with <code>arc.verify</code> · Every factual claim is bound to a primary source.</footer>
</body>
</html>
'''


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

    p_check = sub.add_parser('check', help='Validate claim-evidence bindings and source integrity')
    p_check.add_argument('path', help='Report JSON file path')
    p_check.add_argument('--strict', action='store_true', help='Require a passing independent review block')
    p_check.add_argument('--check-links', action='store_true', help='Probe source URLs over HTTP to catch dead or 404 links')
    p_check.add_argument('--link-timeout', type=float, default=10.0, help='Per-URL HTTP timeout in seconds (default: 10)')
    p_check.add_argument('--json', action='store_true', dest='as_json', help='Emit machine-readable JSON result')

    p_render = sub.add_parser('render', help='Validate and render a report to Markdown or standalone HTML')
    p_render.add_argument('path', help='Report JSON file path')
    p_render.add_argument('--format', choices=['md', 'html'], default='md')
    p_render.add_argument('--output', help='Write output to file instead of stdout')
    p_render.add_argument('--strict', action='store_true', help='Require passing independent review before rendering')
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

        report = _load_json(args.path)
        errors = validate_local_report(report, strict=args.strict)
        if args.command == 'check' and args.check_links and not errors:
            errors.extend(check_source_links(report, timeout=args.link_timeout))

        if args.command == 'check':
            payload = {
                'valid': not errors,
                'strict': args.strict,
                'claims': len(report.get('claims', [])) if isinstance(report, dict) and isinstance(report.get('claims'), list) else 0,
                'sources': len(report.get('sources', [])) if isinstance(report, dict) and isinstance(report.get('sources'), list) else 0,
                'errors': errors,
            }
            if args.as_json:
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            elif not errors:
                print(f'OK: {args.path} passed verification ({payload["claims"]} claims, {payload["sources"]} sources, strict={args.strict})')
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
            rendered = render_markdown(report) if args.format == 'md' else render_html(report)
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
