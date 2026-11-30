import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from arc.verify import main, render_html, render_markdown, template, validate_local_report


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


if __name__ == '__main__':
    unittest.main()
