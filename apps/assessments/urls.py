from django.urls import path
from . import views, annual_views, views_grading, views_interventions, views_sms, views_monitoring, views_leadership

app_name = 'assessments'

urlpatterns = [
    path('components/', views.manage_components, name='components'),
    path('marks/entry/', views.mark_entry, name='mark_entry'),
    path('marks/entry/<int:section_id>/<int:subject_id>/', views.mark_entry_grid, name='mark_entry_grid'),
    path('marks/save/', views.save_marks, name='save_marks'),
    path('marks/review/', views.mark_review, name='review'),
    path('marks/approve/', views.approve_marks, name='approve_marks'),
    path('period-close/', views.period_close, name='period_close'),
    path('period-lock/<int:period_id>/toggle/', views.toggle_period_lock, name='toggle_period_lock'),
    path('locks/', views.manage_mark_locks, name='manage_locks'),
    path('locks/<int:lock_id>/toggle/', views.toggle_mark_lock, name='toggle_mark_lock'),
    path('locks/<int:lock_id>/delete/', views.delete_mark_lock, name='delete_mark_lock'),
    path('locks/quick-toggle/', views.quick_toggle_grid_lock, name='quick_toggle_grid_lock'),
    path('report-cards/', views.report_cards, name='report_cards'),

    # Exam & Test Results SMS Dispatcher Routes
    path('sms-results/', views_sms.exam_results_sms_dashboard, name='exam_results_sms'),
    path('sms-results/send/', views_sms.exam_results_sms_send_api, name='exam_results_sms_send'),
    path('sms-results/preview-api/<int:component_id>/<int:section_id>/', views_sms.exam_results_sms_preview_modal_api, name='exam_results_sms_preview_modal'),
    path('sms-results/test-all-subjects-preview-api/<int:section_id>/', views_sms.test_all_subjects_sms_preview_modal_api, name='test_all_subjects_sms_preview_modal'),
    path('sms-results/test-all-subjects-send/', views_sms.test_all_subjects_sms_send_api, name='test_all_subjects_sms_send'),
    path('sms-results/history/', views_sms.exam_results_sms_history, name='exam_results_sms_history'),

    # Report Card SMS Dispatcher Routes
    path('report-cards/sms-dispatch/', views_sms.report_cards_sms_dashboard, name='report_cards_sms'),
    path('report-cards/sms-send/', views_sms.report_cards_sms_send_api, name='report_cards_sms_send'),
    path('report-cards/sms-preview-api/<int:section_id>/', views_sms.report_cards_sms_preview_modal_api, name='report_cards_sms_preview_modal'),
    path('report-cards/sms-history/', views_sms.report_cards_sms_history, name='report_cards_sms_history'),
    path('sms-jobs/<uuid:job_id>/', views_sms.bulk_message_job_status, name='bulk_message_job_status'),

    # Flexible Grading Scale & Policy Routes
    path('grading-scales/', views_grading.grading_scale_list, name='grading_scales'),
    path('grading-scales/save/', views_grading.save_grading_scale, name='save_grading_scale'),
    path('grading-scales/rule/save/', views_grading.save_grading_rule, name='save_grading_rule'),
    path('grading-scales/rule/<int:rule_id>/delete/', views_grading.delete_grading_rule, name='delete_grading_rule'),
    path('grading-scales/<int:scale_id>/set-default/', views_grading.set_default_grading_scale, name='set_default_grading_scale'),

    # Academic Intervention & Performance Tracking Routes
    path('interventions/', views_interventions.intervention_dashboard, name='interventions'),
    path('interventions/create/', views_interventions.create_intervention_view, name='create_intervention'),
    path('interventions/<int:pk>/update/', views_interventions.update_intervention_view, name='update_intervention'),
    path('interventions/<int:pk>/sms/', views_interventions.send_parent_sms_view, name='send_parent_sms'),

    # Seattle Academy Student Lesson & Bi-Weekly Performance Monitoring Routes (E, S, N, P)
    path('monitoring/', views_monitoring.student_monitoring_dashboard, name='student_monitoring'),
    path('monitoring/create/', views_monitoring.create_monitoring_sheet, name='create_monitoring_sheet'),
    path('monitoring/<int:sheet_id>/', views_monitoring.student_monitoring_sheet_entry, name='monitoring_sheet_entry'),
    path('monitoring/quick-save/', views_monitoring.quick_save_monitoring_entry, name='quick_save_monitoring_entry'),
    path('monitoring/entry/<int:entry_id>/intervention/', views_monitoring.create_intervention_from_monitoring, name='create_intervention_from_monitoring'),
    path('monitoring/<int:sheet_id>/formalize-interventions/', views_monitoring.batch_formalize_interventions, name='batch_formalize_interventions'),
    path('monitoring/<int:sheet_id>/print/', views_monitoring.print_official_monitoring_sheet, name='print_official_monitoring_sheet'),
    path('monitoring/<int:sheet_id>/delete/', views_monitoring.delete_monitoring_sheet, name='delete_monitoring_sheet'),

    # Executive Academic Intelligence & Leadership Command Center (Seattle Academy QA)
    path('command-center/', views_leadership.academic_command_center, name='academic_command_center'),

    # Annual Promotion Engine
    path('annual-dashboard/', annual_views.annual_dashboard, name='annual_dashboard'),
    path('annual-calculate-all/', annual_views.calculate_all_annual_results, name='calculate_all_annual_results'),
    path('annual-calculate/<int:section_id>/', annual_views.calculate_annual_results, name='calculate_annual_results'),
    path('annual-review/<int:section_id>/', annual_views.annual_review, name='annual_review'),
    path('annual-rollover/<int:section_id>/', annual_views.execute_rollover, name='execute_rollover'),
    path('annual-rollover-all/', annual_views.execute_all_rollovers, name='execute_all_rollovers'),
]

