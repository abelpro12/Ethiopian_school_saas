from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.http import JsonResponse
from django.shortcuts import redirect

from core.permissions.roles import allowed_roles_for, has_role


class RoleAccessMiddleware:
    """Enforce core.permissions.roles route policy before any view runs."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        match = getattr(request, 'resolver_match', None)
        allowed = allowed_roles_for(match.view_name if match else None)
        if allowed is None:
            return None

        user = getattr(request, 'user', None)
        if not user or not user.is_authenticated:
            return redirect_to_login(request.get_full_path())

        if has_role(user, allowed):
            return None

        wants_json = (
            request.headers.get('x-requested-with') == 'XMLHttpRequest'
            or 'application/json' in request.headers.get('accept', '')
            or '/api/' in request.path
        )
        if wants_json:
            return JsonResponse({'success': False, 'error': 'You do not have permission to access this page.'}, status=403)
        messages.error(request, 'You do not have permission to access that page.')
        return redirect('index')
