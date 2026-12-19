from django.urls import path

from reporting import views as reporting_views

from . import (
    acceptance_views,
    additional_testing_views,
    certificate_views,
    clients,
    dashboard,
    dates_views,
    event_views,
    reassessment_views,
    rejection_views,
    views,
)

app_name = "quality"
urlpatterns = [
    # The home page opens the person's dashboard tab (quality/role_dashboards.py).
    path("", dashboard.home, name="dashboard"),
    path("flow/", dashboard.flow, name="flow"),
    path("dashboard/quality/", dashboard.quality, name="quality_dashboard"),
    path("dashboard/reviewer/", dashboard.reviewer, name="reviewer_dashboard"),
    path("dashboard/analyst/", dashboard.analyst, name="analyst_dashboard"),
    path("dashboard/auditor/", dashboard.auditor, name="auditor_dashboard"),
    path("dashboard/admin/", dashboard.administrator, name="admin_dashboard"),
    path("clients/", clients.clients, name="clients"),
    path("clients/new/", clients.client_new, name="client_new"),
    path("lots/", views.lot_list, name="lot_list"),
    path("lots/new/", views.lot_new, name="lot_new"),
    path("lots/<int:pk>/", views.lot_detail, name="lot_detail"),
    # The export reads every app's records, so it lives in reporting; it is part of the lot.
    path("lots/<int:pk>/record/", reporting_views.lot_record_export, name="lot_record"),
    path("lots/<int:pk>/receipt/new/", views.receipt_new, name="receipt_new"),
    path("lots/<int:pk>/receipt/correct/", views.receipt_correct, name="receipt_correct"),
    path("lots/<int:pk>/quality-events/new/", event_views.event_link, name="lot_event_new"),
    path(
        "quality-events/tests/<int:pk>/new/",
        event_views.event_link,
        {"target": "test"},
        name="test_event_new",
    ),
    path(
        "quality-events/<int:pk>/correct/",
        event_views.event_link,
        {"change": "correct"},
        name="event_correct",
    ),
    path(
        "quality-events/<int:pk>/withdraw/",
        event_views.event_link,
        {"change": "withdraw"},
        name="event_withdraw",
    ),
    path("quality-events/due/", event_views.events_due, name="events_due"),
    path("quality-events/<int:pk>/deadline/", event_views.event_deadline, name="event_deadline"),
    path(
        "quality-events/<int:pk>/deadline/clear/",
        event_views.event_deadline,
        {"clear": True},
        name="event_deadline_clear",
    ),
    path("lots/<int:pk>/dates/", dates_views.lot_dates, name="lot_dates"),
    path(
        "lots/<int:pk>/additional-testing/new/",
        additional_testing_views.additional_testing_new,
        name="additional_testing_new",
    ),
    path(
        "additional-testing/<int:pk>/",
        additional_testing_views.additional_testing_detail,
        name="additional_testing_detail",
    ),
    path(
        "additional-testing/<int:pk>/conclude/",
        additional_testing_views.additional_testing_conclude,
        name="additional_testing_conclude",
    ),
    path(
        "lots/<int:pk>/reassessments/new/",
        reassessment_views.reassessment_new,
        name="reassessment_new",
    ),
    path(
        "reassessments/<int:pk>/",
        reassessment_views.reassessment_detail,
        name="reassessment_detail",
    ),
    path(
        "reassessments/<int:pk>/tests/",
        reassessment_views.reassessment_tests,
        name="reassessment_tests",
    ),
    path(
        "reassessments/<int:pk>/conclude/",
        reassessment_views.reassessment_conclude,
        name="reassessment_conclude",
    ),
    path(
        "reassessments/<int:pk>/withdraw/",
        reassessment_views.reassessment_withdraw,
        name="reassessment_withdraw",
    ),
    path(
        "lots/<int:pk>/supplier-certificates/new/",
        certificate_views.certificate_new,
        name="certificate_new",
    ),
    path(
        "supplier-certificates/<int:pk>/",
        certificate_views.certificate_detail,
        name="certificate_detail",
    ),
    path(
        "supplier-certificates/<int:pk>/correct/",
        certificate_views.certificate_correct,
        name="certificate_correct",
    ),
    path(
        "supplier-certificates/<int:pk>/withdraw/",
        certificate_views.certificate_withdraw,
        name="certificate_withdraw",
    ),
    path(
        "supplier-results/<int:pk>/propose/",
        acceptance_views.acceptance_new,
        name="acceptance_new",
    ),
    path(
        "supplier-result-acceptances/<int:pk>/",
        acceptance_views.acceptance_detail,
        name="acceptance_detail",
    ),
    path(
        "supplier-result-acceptances/<int:pk>/accept/",
        acceptance_views.acceptance_accept,
        name="acceptance_accept",
    ),
    path(
        "supplier-result-acceptances/<int:pk>/withdraw/",
        acceptance_views.acceptance_withdraw,
        name="acceptance_withdraw",
    ),
    path("lots/<int:pk>/samples/new/", views.sample_new, name="sample_new"),
    path("samples/<int:pk>/results/new/", views.result_new, name="result_new"),
    path("results/<int:pk>/review/", views.sign, {"action": "review"}, name="review"),
    path("lots/<int:pk>/disposition/", views.sign, {"action": "disposition"}, name="disposition"),
    path("lots/<int:pk>/reject/", rejection_views.lot_reject, name="lot_reject"),
    path("lots/<int:pk>/cancel/", rejection_views.lot_cancel, name="lot_cancel"),
]
