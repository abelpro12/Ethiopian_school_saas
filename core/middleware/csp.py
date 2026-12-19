"""
Content-Security-Policy header.

Starts in report-only mode (CSP_REPORT_ONLY=True): browsers report what the
policy *would* block to /csp-report/ (logged as warnings) without breaking
pages. Once the logs are quiet, set CSP_REPORT_ONLY=False to enforce.
"""
from django.conf import settings


def build_policy(policy):
    return '; '.join(f"{directive} {' '.join(sources)}".strip() for directive, sources in policy.items())


class ContentSecurityPolicyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        policy = dict(getattr(settings, 'CSP_POLICY', {}))
        report_uri = getattr(settings, 'CSP_REPORT_URI', '/csp-report/')
        if report_uri:
            policy['report-uri'] = [report_uri]
        self.header_value = build_policy(policy)
        self.header_name = ('Content-Security-Policy-Report-Only'
                            if getattr(settings, 'CSP_REPORT_ONLY', True) else 'Content-Security-Policy')

    def __call__(self, request):
        response = self.get_response(request)
        if self.header_value and self.header_name not in response:
            response[self.header_name] = self.header_value
        return response
