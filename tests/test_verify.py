import io
import json
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from arc.site import ROOT, build
from arc.verify import (
    annotate_draft,
    check_evidence_age,
    check_source_links,
    extract_from_markdown,
    fix_bidirectional_links,
    main,
    render_badge,
    render_html,
    render_markdown,
    render_pr_comment,
    template,
    validate_local_report,
)


def passing_report():
    doc = template('Sample verification')
    doc['review'] = {
        'reviewer': 'independent-reviewer',
        'verdict': 'pass',
        'checked_at': '2026-11-30',
        'notes': 'Verified S1 directly against the primary source; no counterexample found.',
    }
    return doc


class VerifyEngineTests(unittest.TestCase):
    def test_template_passes_default_check_and_fails_strict_until_reviewed(self):
        doc = template('Starter')
        self.assertEqual(validate_local_report(doc, strict=False), [])
        strict_errors = validate_local_report(doc, strict=True)
        fields = {e['field'] for e in strict_errors}
        self.assertIn('review.reviewer', fields)
        self.assertIn('review.verdict', fields)

    def test_passing_report_passes_strict_mode(self):
        self.assertEqual(validate_local_report(passing_report(), strict=True), [])

    def test_fact_without_source_is_rejected(self):
        doc = passing_report()
        doc['claims'][0]['source_ids'] = []
        doc['sources'][0]['supports'] = ['C2']
        errors = validate_local_report(doc)
        self.assertTrue(any(e['field'] == 'claims.C1.source_ids' and 'primary source' in e['message'] for e in errors))

    def test_bidirectional_mismatch_reports_exact_ids(self):
        doc = passing_report()
        doc['sources'][0]['supports'] = ['C1']  # drops C2 while C2 still cites S1
        errors = validate_local_report(doc)
        self.assertTrue(any('C2' in e['message'] and 'S1' in e['message'] for e in errors))

    def test_invalid_url_and_duplicate_ids_are_reported(self):
        doc = passing_report()
        doc['sources'][0]['url'] = 'ftp://invalid.example/file'
        doc['claims'].append(dict(doc['claims'][0]))
        errors = validate_local_report(doc)
        fields = {e['field'] for e in errors}
        self.assertIn('sources.S1.url', fields)
        self.assertIn('claims[2].id', fields)

    def test_render_html_escapes_untrusted_text(self):
        doc = passing_report()
        doc['title'] = '<script>alert(1)</script>'
        doc['claims'][0]['text'] = 'Check <b>tag</b> & quote'
        out = render_html(doc)
        self.assertNotIn('<script>alert(1)</script>', out)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', out)
        self.assertIn('#source-S1', out)

    def test_render_markdown_contains_findings_sources_and_review(self):
        md = render_markdown(passing_report())
        self.assertIn('## Findings', md)
        self.assertIn('### C1 · Fact', md)
        self.assertIn('## Sources', md)
        self.assertIn('## Independent review', md)


class VerifyCliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_cli_init_check_and_render_end_to_end(self):
        report_path = self.root / 'demo.json'
        html_path = self.root / 'demo.html'
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(['init', str(report_path), '--title', 'Demo']), 0)
        self.assertTrue(report_path.is_file())

        # Default check passes
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(['check', str(report_path), '--json']), 0)
        result = json.loads(out.getvalue())
        self.assertTrue(result['valid'])

        # Strict check fails before review
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(['check', str(report_path), '--strict', '--json']), 1)
        self.assertFalse(json.loads(out.getvalue())['valid'])

        # Fill review -> strict check and render pass
        doc = json.loads(report_path.read_text(encoding='utf-8'))
        doc['review'] = {
            'reviewer': 'red-team-session',
            'verdict': 'pass',
            'checked_at': '2026-11-30',
            'notes': 'Primary source checked.',
        }
        report_path.write_text(json.dumps(doc, indent=2), encoding='utf-8')

        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(['render', str(report_path), '--format', 'html', '--output', str(html_path), '--strict']), 0)
        self.assertTrue(html_path.is_file())
        self.assertIn('ARC VERIFIED REPORT', html_path.read_text(encoding='utf-8'))

    def test_cli_render_blocks_invalid_report(self):
        bad_path = self.root / 'bad.json'
        bad_path.write_text(json.dumps({'title': 'Broken', 'as_of': '2026-11-30', 'claims': [], 'sources': [], 'unknowns': [], 'limitations': []}), encoding='utf-8')
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(main(['render', str(bad_path), '--format', 'md']), 1)
        self.assertIn('FAIL:', err.getvalue())

    def test_check_links_detects_404_and_accepts_200_with_head_fallback(self):
        class Handler(BaseHTTPRequestHandler):
            def do_HEAD(self):
                if self.path == '/ok':
                    self.send_response(200); self.end_headers()
                elif self.path == '/get-only':
                    self.send_response(405); self.end_headers()
                else:
                    self.send_response(404); self.end_headers()

            def do_GET(self):
                if self.path in ('/ok', '/get-only'):
                    self.send_response(200); self.end_headers(); self.wfile.write(b'ok')
                else:
                    self.send_response(404); self.end_headers()

            def log_message(self, format, *args):
                return

        server = HTTPServer(('127.0.0.1', 0), Handler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)

        doc = passing_report()
        doc['sources'][0]['url'] = f'http://127.0.0.1:{port}/get-only'
        self.assertEqual(check_source_links(doc, timeout=2.0), [])

        doc['sources'][0]['url'] = f'http://127.0.0.1:{port}/missing'
        errors = check_source_links(doc, timeout=2.0)
        self.assertEqual(len(errors), 1)
        self.assertIn('HTTP 404', errors[0]['message'])

    def test_site_build_renders_verified_showcase_and_rejects_unreviewed(self):
        showcase_dir = self.root / 'showcase'
        showcase_dir.mkdir()
        (showcase_dir / 'sample-audit.json').write_text(json.dumps(passing_report()), encoding='utf-8')
        out = self.root / 'site'
        snap = {'generated_at': '2026-12-01T00:00:00Z', 'repository': 'mbabby/arc-verify', 'tasks': []}
        build(snap, [], out, showcase_dir=showcase_dir)
        self.assertTrue((out / 'showcase/sample-audit.html').is_file())
        self.assertTrue((out / 'showcase/sample-audit.md').is_file())
        self.assertTrue((out / 'showcase/sample-audit.json').is_file())
        self.assertIn('showcase/sample-audit.html', (out / 'index.html').read_text(encoding='utf-8'))

        # Unreviewed showcase must fail build closed
        (showcase_dir / 'unreviewed.json').write_text(json.dumps(template('Unreviewed')), encoding='utf-8')
        with self.assertRaises(ValueError):
            build(snap, [], out, showcase_dir=showcase_dir)

    def test_extract_from_markdown_and_check_fix_workflow(self):
        draft = self.root / 'draft.md'
        draft.write_text(
            '# Demo Audit\n\n'
            '- The protocol defaults to stateless mode in 2026 per [Spec](https://example.com/spec).\n'
            '- Unsourced claim: 95% of teams never check citations.\n',
            encoding='utf-8',
        )
        out_json = self.root / 'extracted.json'
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(main(['extract', str(draft), '-o', str(out_json)]), 0)
        doc = json.loads(out_json.read_text(encoding='utf-8'))
        self.assertEqual(doc['title'], 'Demo Audit')
        self.assertEqual(len(doc['sources']), 1)
        # Extracted claims stay unverified inference with blank accessed_at until a human/agent opens the source
        self.assertEqual(doc['claims'][0]['kind'], 'inference')
        self.assertEqual(doc['sources'][0]['accessed_at'], '')
        self.assertTrue(any(e['field'] == 'sources.S1.accessed_at' for e in validate_local_report(doc, strict=False)))

        # Stamp accessed_at after verifying source, then break supports and verify --fix repairs it
        doc['sources'][0]['accessed_at'] = '2026-12-01'
        doc['claims'][0]['kind'] = 'fact'
        doc['sources'][0]['supports'] = []
        out_json.write_text(json.dumps(doc), encoding='utf-8')
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(main(['check', str(out_json), '--fix', '--json']), 0)
        res = json.loads(buf.getvalue())
        self.assertTrue(res['valid'])
        self.assertEqual(res['fixed_sources'], 1)

    def test_catches_pr_comment_badge_and_no_footer(self):
        doc = passing_report()
        doc['review']['catches'] = [{
            'draft': 'Old claim about 2025 session header',
            'caught': 'Removed in 2026 stateless spec',
            'fix': 'Bounded claim to 2025 revision',
        }]
        self.assertEqual(validate_local_report(doc, strict=True), [])
        pr_md = render_pr_comment(doc, footer=True)
        self.assertIn('Red-team catches (Before → After)', pr_md)
        self.assertIn('Audited with [ARC Verify]', pr_md)
        self.assertNotIn('Audited with [ARC Verify]', render_pr_comment(doc, footer=False))
        self.assertIn('img.shields.io/badge/ARC_Verify-', render_badge(doc))
        html_out = render_html(doc, footer=True)
        self.assertIn('RED-TEAM CATCH #1', html_out)
        self.assertIn('property="og:title"', html_out)

    def test_bundled_skill_script_matches_arc_verify(self):
        primary = (ROOT / 'arc/verify.py').read_text(encoding='utf-8')
        bundled = (ROOT / '.agents/skills/arc-verify/scripts/verify.py').read_text(encoding='utf-8')
        self.assertEqual(primary, bundled)

    def test_max_age_flags_stale_dates_and_annotate_maps_draft_lines(self):
        from datetime import date
        doc = passing_report()
        doc['as_of'] = '2025-01-01'
        doc['sources'][0]['accessed_at'] = '2025-01-01'
        stale = check_evidence_age(doc, 90, reference_date=date(2026, 12, 2))
        fields = {e['field'] for e in stale}
        self.assertIn('as_of', fields)
        self.assertIn('sources.S1.accessed_at', fields)

        draft = self.root / 'article.md'
        draft.write_text('# Title\n\n- Line 3 claim backed by [Src](https://example.com/primary-source).\n', encoding='utf-8')
        doc['claims'][0]['line_ref'] = 'L3'
        doc['review']['catches'] = [{'draft': 'Old claim', 'caught': 'Spec changed', 'fix': 'Updated claim'}]
        report_path = self.root / 'r.json'
        report_path.write_text(json.dumps(doc), encoding='utf-8')
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(main(['annotate', str(draft), str(report_path)]), 0)
        out = buf.getvalue()
        self.assertIn('[RED-TEAM CATCH]', out)
        self.assertIn('Draft line `L3`', out)
        self.assertIn('[PASS] C1 (L3)', out)

    def test_github_action_passes_inputs_via_env_not_inline_interpolation(self):
        text = (ROOT / 'action.yml').read_text(encoding='utf-8')
        run_blocks = text.split('run: |')[1:]
        self.assertTrue(run_blocks)
        for block in run_blocks:
            body = block.split('\n    - name:')[0]
            self.assertNotIn('${{', body)

    def test_claude_plugin_has_valid_512_png_icon(self):
        import struct
        manifest = json.loads((ROOT / '.claude-plugin/plugin.json').read_text(encoding='utf-8'))
        icon_rel = manifest.get('icon')
        self.assertTrue(icon_rel)
        icon_path = (ROOT / icon_rel).resolve()
        self.assertTrue(icon_path.is_file(), icon_path)
        header = icon_path.read_bytes()[:24]
        self.assertEqual(header[:8], b'\x89PNG\r\n\x1a\n')
        width, height = struct.unpack('>II', header[16:24])
        self.assertEqual((width, height), (512, 512))


if __name__ == '__main__':
    unittest.main()
