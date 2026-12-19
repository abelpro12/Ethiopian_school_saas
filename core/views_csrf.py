"""Friendlier responses when a CSRF check fails (settings.CSRF_FAILURE_VIEW)."""
import logging

from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.views.csrf import csrf_failure as default_csrf_failure

logger = logging.getLogger('security.csrf')


def csrf_failure(request, reason=''):
    logger.warning('CSRF check failed: %s %s (%s)', request.method, request.path, reason)

    # A login page left open too long: send them back to a fresh one instead of a bare 403.
    if request.path == reverse('login'):
        messages.warning(request, 'Your sign-in page expired. Please sign in again.')
        return redirect(request.get_full_path())

    wants_json = (request.headers.get('x-requested-with') == 'XMLHttpRequest'
                  or 'application/json' in request.headers.get('accept', '')
                  or request.content_type == 'application/json')
    if wants_json:
        return JsonResponse({'success': False, 'error': 'Your session expired. Please reload the page.'}, status=403)

    return default_csrf_failure(request, reason=reason)
