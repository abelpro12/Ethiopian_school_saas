from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from core.health import health_check_view, readiness_check_view, workers_check_view
from core.views_csp import csp_report
from apps.accounts.views import (
    force_change_password, update_my_credentials, setup_account_password, forgot_password,
    two_factor_setup, two_factor_verify, two_factor_manage, two_factor_admin_reset, set_user_language,
)

urlpatterns = [
    path('admin/', admin.site.urls),
    path('health/', health_check_view, name='health_check'),
    path('ready/', readiness_check_view, name='readiness_check'),
    path('health/workers/', workers_check_view, name='workers_check'),

    # Accounts — accessible before TenantMiddleware blocks
    path('accounts/change-password/', force_change_password, name='force_change_password'),
    path('accounts/setup-password/<str:uidb64>/<str:token>/', setup_account_password, name='setup_account_password'),
    path('accounts/update-credentials/', update_my_credentials, name='update_my_credentials'),
    path('accounts/forgot-password/', forgot_password, name='forgot_password'),
    path('i18n/setlang/', set_user_language, name='set_language'),
    path('csp-report/', csp_report, name='csp_report'),
    path('accounts/2fa/setup/', two_factor_setup, name='two_factor_setup'),
    path('accounts/2fa/verify/', two_factor_verify, name='two_factor_verify'),
    path('accounts/2fa/', two_factor_manage, name='two_factor_manage'),
    path('accounts/2fa/reset/<uuid:user_id>/', two_factor_admin_reset, name='two_factor_admin_reset'),

    path('verify/<str:token>/', include('apps.reports.urls_verify')),
    path('reports/', include('apps.reports.urls_reports')),
    path('payments/', include('apps.payments.urls')),
    path('api/v1/', include('apps.api.urls')),
    path('academics/', include('apps.academics.urls')),
    path('students/', include('apps.students.urls', namespace='students')),
    path('teachers/', include('apps.teachers.urls', namespace='teachers')),
    path('parents/', include('apps.parents.urls', namespace='parents')),
    path('finance/', include('apps.finance.urls', namespace='finance')),
    path('enrollment/', include('apps.enrollment.urls', namespace='enrollment')),
    path('super-admin/', include('apps.platform_management.urls', namespace='platform')),
    path('subscriptions/', include('apps.subscriptions.urls', namespace='subscriptions')),
    path('', include('apps.schools.urls')),
    path('messaging/', include('apps.messaging.urls', namespace='messaging')),
    path('homework/', include('apps.homework.urls', namespace='homework')),
    path('discipline/', include('apps.discipline.urls', namespace='discipline')),
    path('library/', include('apps.library.urls', namespace='library')),
    path('calendar/', include('apps.academics.urls_calendar')),
    path('admission/', include('apps.students.urls_admission')),
    path('assessments/', include('apps.assessments.urls', namespace='assessments')),
    path('attendance/', include('apps.attendance.urls', namespace='attendance')),
    path('hr/', include('apps.hr.urls', namespace='hr')),
    path('timetable/', include('apps.timetable.urls', namespace='timetable')),
    path('video-calls/', include('apps.video_calls.urls', namespace='video_calls')),
    path('examinations/', include('apps.examinations.urls', namespace='examinations')),
    path('audit/', include('apps.audit.urls', namespace='audit')),
    path('communication/', include('apps.communication.urls', namespace='communication')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
