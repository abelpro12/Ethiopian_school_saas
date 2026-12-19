import json
import logging

from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

logger = logging.getLogger('security.csp')
MAX_REPORT_BYTES = 8 * 1024


@csrf_exempt
@require_POST
def csp_report(request):
    """Receive browser CSP violation reports and log them (no data stored)."""
    body = request.body[:MAX_REPORT_BYTES]
    try:
        report = json.loads(body or b'{}').get('csp-report', {})
    except (ValueError, AttributeError):
        return HttpResponse(status=400)
    logger.warning('CSP violation: %s blocked %s on %s',
                   str(report.get('violated-directive', ''))[:100],
                   str(report.get('blocked-uri', ''))[:200],
                   str(report.get('document-uri', ''))[:200])
    return HttpResponse(status=204)
