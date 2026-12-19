"""Content-Security-Policy header and the violation-report endpoint."""
import json

from django.test import TestCase, override_settings

REPORT_ONLY = 'Content-Security-Policy-Report-Only'
ENFORCE = 'Content-Security-Policy'


class CSPHeaderTests(TestCase):
    def test_report_only_header_on_pages_by_default(self):
        resp = self.client.get('/accounts/login/')
        self.assertIn(REPORT_ONLY, resp)
        self.assertNotIn(ENFORCE, resp)
        policy = resp[REPORT_ONLY]
        self.assertIn("default-src 'self'", policy)
        self.assertIn('report-uri /csp-report/', policy)
        self.assertIn('https://checkout.chapa.co', policy)

    @override_settings(CSP_REPORT_ONLY=False)
    def test_enforcing_header_when_switched_on(self):
        resp = self.client.get('/accounts/login/')
        self.assertIn(ENFORCE, resp)
        self.assertNotIn(REPORT_ONLY, resp)


class CSPReportEndpointTests(TestCase):
    def post(self, body, content_type='application/csp-report'):
        return self.client.post('/csp-report/', data=body, content_type=content_type)

    def test_valid_report_is_logged_and_accepted(self):
        report = {'csp-report': {'violated-directive': 'script-src', 'blocked-uri': 'https://evil.example/x.js',
                                 'document-uri': 'https://school.example/dashboard/'}}
        with self.assertLogs('security.csp', level='WARNING') as logs:
            resp = self.post(json.dumps(report))
        self.assertEqual(resp.status_code, 204)
        self.assertIn('evil.example', logs.output[0])

    def test_bad_json_rejected(self):
        self.assertEqual(self.post('not json').status_code, 400)
        self.assertEqual(self.post('[1, 2]').status_code, 400)

    def test_get_not_allowed_and_no_login_or_csrf_needed(self):
        self.assertEqual(self.client.get('/csp-report/').status_code, 405)
        csrf_client = self.client_class(enforce_csrf_checks=True)
        with self.assertLogs('security.csp', level='WARNING'):
            resp = csrf_client.post('/csp-report/', data='{}', content_type='application/json')
        self.assertEqual(resp.status_code, 204)
