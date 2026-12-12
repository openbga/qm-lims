from django.urls import path

from . import evidence_views, proficiency_views, views

app_name = "catalog"
urlpatterns = [
    path("", views.specification_list, name="specifications"),
    path("specifications/new/", views.specification_new, name="specification_new"),
    path("specifications/<int:pk>/", views.specification_detail, name="specification"),
    path(
        "specifications/<int:pk>/versions/new/",
        views.specification_version_new,
        name="specification_version_new",
    ),
    path(
        "specification-versions/<int:pk>/",
        views.specification_revision,
        name="specification_revision",
    ),
    path("specification-versions/<int:pk>/tests/new/", views.test_new, name="test_new"),
    path(
        "specification-versions/<int:pk>/tests/<int:line_pk>/remove/",
        views.test_remove,
        name="test_remove",
    ),
    path(
        "specification-versions/<int:pk>/approve/",
        views.specification_approve,
        name="specification_approve",
    ),
    path(
        "specification-versions/<int:pk>/withdraw/",
        views.specification_withdraw,
        name="specification_withdraw",
    ),
    path("methods/", views.method_list, name="methods"),
    path("methods/new/", views.method_new, name="method_new"),
    path("methods/<int:pk>/", views.method_detail, name="method"),
    path("methods/<int:pk>/versions/new/", views.method_version_new, name="method_version_new"),
    path("method-versions/<int:pk>/approve/", views.method_approve, name="method_approve"),
    path("method-versions/<int:pk>/qc-checks/new/", views.qc_check_new, name="qc_check_new"),
    path(
        "method-versions/<int:pk>/qc-checks/<int:check_pk>/remove/",
        views.qc_check_remove,
        name="qc_check_remove",
    ),
    path(
        "method-versions/<int:pk>/resources/new/",
        views.method_resource_new,
        name="method_resource_new",
    ),
    path(
        "method-versions/<int:pk>/resources/<int:resource_pk>/remove/",
        views.method_resource_remove,
        name="method_resource_remove",
    ),
    path(
        "method-versions/<int:pk>/calculation/",
        views.calculation_set,
        name="calculation_set",
    ),
    path(
        "method-versions/<int:pk>/calculation/clear/",
        views.calculation_clear,
        name="calculation_clear",
    ),
    path(
        "method-versions/<int:pk>/calculation-inputs/new/",
        views.calculation_input_new,
        name="calculation_input_new",
    ),
    path(
        "method-versions/<int:pk>/calculation-inputs/<int:input_pk>/remove/",
        views.calculation_input_remove,
        name="calculation_input_remove",
    ),
    path(
        "method-versions/<int:pk>/file-import/",
        views.file_import_set,
        name="file_import_set",
    ),
    path(
        "method-versions/<int:pk>/file-import/clear/",
        views.file_import_clear,
        name="file_import_clear",
    ),
    path(
        "method-versions/<int:pk>/plate-count/",
        views.plate_count_set,
        name="plate_count_set",
    ),
    path(
        "method-versions/<int:pk>/plate-count/clear/",
        views.plate_count_clear,
        name="plate_count_clear",
    ),
    path("method-versions/<int:pk>/withdraw/", views.method_withdraw, name="method_withdraw"),
    path(
        "method-versions/<int:pk>/suitability/",
        evidence_views.suitability_set,
        name="suitability_set",
    ),
    path("method-evidence/", evidence_views.evidence_list, name="evidence_list"),
    path("method-evidence/new/", evidence_views.evidence_new, name="evidence_new"),
    path("method-evidence/<int:pk>/", evidence_views.evidence_detail, name="evidence_detail"),
    path("method-evidence/<int:pk>/change/", evidence_views.evidence_edit, name="evidence_edit"),
    path(
        "method-evidence/<int:pk>/characteristics/new/",
        evidence_views.characteristic_new,
        name="evidence_characteristic_new",
    ),
    path(
        "method-evidence/<int:pk>/characteristics/<int:item_pk>/remove/",
        evidence_views.characteristic_remove,
        name="evidence_characteristic_remove",
    ),
    path(
        "method-evidence/<int:pk>/approve/",
        evidence_views.evidence_approve,
        name="evidence_approve",
    ),
    path(
        "method-evidence/<int:pk>/withdraw/",
        evidence_views.evidence_withdraw,
        name="evidence_withdraw",
    ),
    path("proficiency/", proficiency_views.proficiency_list, name="proficiency_list"),
    path("proficiency/new/", proficiency_views.proficiency_new, name="proficiency_new"),
    path("proficiency/<int:pk>/", proficiency_views.proficiency_detail, name="proficiency_detail"),
    path("proficiency/<int:pk>/plan/", proficiency_views.proficiency_edit, name="proficiency_edit"),
    path(
        "proficiency/<int:pk>/report/",
        proficiency_views.proficiency_report,
        name="proficiency_report",
    ),
    path(
        "proficiency/<int:pk>/results/new/",
        proficiency_views.proficiency_result_new,
        name="proficiency_result_new",
    ),
    path(
        "proficiency/<int:pk>/results/<int:result_pk>/remove/",
        proficiency_views.proficiency_result_remove,
        name="proficiency_result_remove",
    ),
    path(
        "proficiency/<int:pk>/review/",
        proficiency_views.proficiency_review,
        name="proficiency_review",
    ),
    path(
        "proficiency/<int:pk>/follow-up/",
        proficiency_views.proficiency_follow_up,
        name="proficiency_follow_up",
    ),
    path(
        "proficiency/<int:pk>/close/", proficiency_views.proficiency_close, name="proficiency_close"
    ),
    path(
        "proficiency/<int:pk>/cancel/",
        proficiency_views.proficiency_cancel,
        name="proficiency_cancel",
    ),
    path("materials/", views.material_list, name="materials"),
    path("materials/new/", views.material_new, name="material_new"),
]
