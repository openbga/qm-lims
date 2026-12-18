from django.urls import path

from . import issuer_views, views

app_name = "reporting"
urlpatterns = [
    path("reports/issuer/", issuer_views.details, name="issuer"),
    path("reports/issuer/new/", issuer_views.new, name="issuer_new"),
    path("reports/issuer/<int:pk>/approve/", issuer_views.approve, name="issuer_approve"),
    path("reports/", views.report_list, name="list"),
    path("reports/new/", views.report_new, name="new"),
    path("reports/check/", views.check, name="check"),
    path("reports/issue/<int:lot_pk>/", views.issue_preview, name="issue_preview"),
    path("reports/issue/<int:lot_pk>/sign/", views.issue_sign, name="issue_sign"),
    path("reports/<int:pk>/", views.report_detail, name="detail"),
    path("reports/<int:pk>/amend/", views.amend_preview, name="amend_preview"),
    path("reports/<int:pk>/amend/sign/", views.amend_sign, name="amend_sign"),
    path("reports/<int:pk>/withdraw/", views.withdraw, name="withdraw"),
    path("reports/<int:pk>/notifications/new/", views.notify, name="notify"),
    path("reports/<int:pk>/recipients/new/", views.add_recipient, name="recipient_add"),
    path(
        "reports/<int:pk>/recipients/<int:recipient_pk>/unreachable/",
        views.unreachable,
        name="recipient_unreachable",
    ),
    path("reports/<int:pk>/recipients/none/", views.no_recipient, name="no_recipient"),
    path("reports/<int:pk>/versions/<int:number>/", views.version_detail, name="version"),
    path("reports/<int:pk>/versions/<int:number>/pdf/", views.version_pdf, name="pdf"),
    path("reports/<int:pk>/versions/<int:number>/data/", views.version_data, name="data"),
]
