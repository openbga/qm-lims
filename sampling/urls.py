from django.urls import path

from . import sample_views, views

app_name = "sampling"
urlpatterns = [
    path("", views.lot_list, name="lots"),
    path("lots/<int:pk>/", views.lot_detail, name="lot"),
    path("lots/<int:pk>/requirements/", views.assign, name="assign"),
    path("lots/<int:pk>/requirements/replace/", views.replace, name="replace"),
    path("lots/<int:pk>/requirements/decide/", views.decide, name="decide"),
    path("lots/<int:pk>/sampling/new/", views.sampling_new, name="sampling_new"),
    path("records/<int:pk>/correct/", views.sampling_correct, name="sampling_correct"),
    path("records/<int:pk>/deviation/", views.deviation_assess, name="deviation_assess"),
    path("samples/", sample_views.sample_list, name="sample_list"),
    path("samples/<int:pk>/", sample_views.sample_detail, name="sample_detail"),
    path("samples/<int:pk>/receive/", sample_views.sample_receive, name="sample_receive"),
    path("samples/<int:pk>/receipt/assess/", sample_views.receipt_assess, name="receipt_assess"),
    path("samples/<int:pk>/move/", sample_views.sample_move, name="sample_move"),
    path("samples/<int:pk>/dispose/", sample_views.sample_dispose, name="sample_dispose"),
    path("plans/", views.plan_list, name="plans"),
    path("plans/new/", views.plan_new, name="plan_new"),
    path("plans/<int:pk>/", views.plan_detail, name="plan"),
    path("plans/<int:pk>/versions/new/", views.plan_version_new, name="plan_version_new"),
    path("plan-versions/<int:pk>/approve/", views.plan_approve, name="plan_approve"),
    path("plan-versions/<int:pk>/withdraw/", views.plan_withdraw, name="plan_withdraw"),
]
