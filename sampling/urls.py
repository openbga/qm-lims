from django.urls import path

from . import aliquot_views, preparation_views, sample_views, views

app_name = "sampling"
urlpatterns = [
    path("", views.lot_list, name="lots"),
    path("lots/<int:pk>/", views.lot_detail, name="lot"),
    path("lots/<int:pk>/requirements/", views.assign, name="assign"),
    path("lots/<int:pk>/requirements/replace/", views.replace, name="replace"),
    path("lots/<int:pk>/requirements/decide/", views.decide, name="decide"),
    path("lots/<int:pk>/requirements/inspection/", views.inspection, name="inspection"),
    path("lots/<int:pk>/sampling/new/", views.sampling_new, name="sampling_new"),
    path("records/<int:pk>/correct/", views.sampling_correct, name="sampling_correct"),
    path("records/<int:pk>/deviation/", views.deviation_assess, name="deviation_assess"),
    path("samples/", sample_views.sample_list, name="sample_list"),
    path("samples/<int:pk>/", sample_views.sample_detail, name="sample_detail"),
    path("samples/<int:pk>/receive/", sample_views.sample_receive, name="sample_receive"),
    path("samples/<int:pk>/receipt/assess/", sample_views.receipt_assess, name="receipt_assess"),
    path("samples/<int:pk>/move/", sample_views.sample_move, name="sample_move"),
    path("samples/<int:pk>/dispose/", sample_views.sample_dispose, name="sample_dispose"),
    path("samples/<int:pk>/aliquots/new/", aliquot_views.aliquot_new, name="aliquot_new"),
    path("aliquots/<int:pk>/", aliquot_views.aliquot_detail, name="aliquot_detail"),
    path("aliquots/<int:pk>/aliquots/new/", aliquot_views.aliquot_take, name="aliquot_take"),
    path("aliquots/<int:pk>/move/", aliquot_views.aliquot_move, name="aliquot_move"),
    path("aliquots/<int:pk>/used-up/", aliquot_views.aliquot_used_up, name="aliquot_used_up"),
    path("aliquots/<int:pk>/dispose/", aliquot_views.aliquot_dispose, name="aliquot_dispose"),
    path("aliquots/<int:pk>/withdraw/", aliquot_views.aliquot_withdraw, name="aliquot_withdraw"),
    path(
        "samples/<int:pk>/preparations/new/",
        preparation_views.record_preparation,
        name="sample_prepare",
    ),
    path(
        "aliquots/<int:pk>/preparations/new/",
        preparation_views.record_preparation,
        {"from_aliquot": True},
        name="aliquot_prepare",
    ),
    path(
        "preparations/<int:pk>/",
        preparation_views.preparation_detail,
        name="preparation_detail",
    ),
    path(
        "preparations/<int:pk>/correct/",
        preparation_views.change_preparation,
        name="preparation_correct",
    ),
    path(
        "preparations/<int:pk>/withdraw/",
        preparation_views.change_preparation,
        {"withdraw": True},
        name="preparation_withdraw",
    ),
    path("plans/", views.plan_list, name="plans"),
    path("plans/new/", views.plan_new, name="plan_new"),
    path("plans/<int:pk>/", views.plan_detail, name="plan"),
    path("plans/<int:pk>/versions/new/", views.plan_version_new, name="plan_version_new"),
    path("plan-versions/<int:pk>/approve/", views.plan_approve, name="plan_approve"),
    path("plan-versions/<int:pk>/withdraw/", views.plan_withdraw, name="plan_withdraw"),
]
