from django.urls import path

from . import isolate_views, plan_views, views

app_name = "monitoring"

urlpatterns = [
    path("", views.point_list, name="point_list"),
    path("new/", views.point_new, name="point_new"),
    path("<int:pk>/", views.point_detail, name="point_detail"),
    path("<int:pk>/retire/", views.point_retire, name="point_retire"),
    path("<int:pk>/schedules/new/", plan_views.schedule_new, name="schedule_new"),
    path("<int:pk>/limits/new/", views.limits_new, name="limits_new"),
    path("limits/<int:pk>/", views.limits_detail, name="limits_detail"),
    path("limits/<int:pk>/change/", views.limits_edit, name="limits_edit"),
    path("limits/<int:pk>/parameters/new/", views.line_new, name="line_new"),
    path(
        "limits/<int:pk>/parameters/<int:line_pk>/remove/",
        views.line_remove,
        name="line_remove",
    ),
    path("limits/<int:pk>/approve/", views.limits_approve, name="limits_approve"),
    path("limits/<int:pk>/trend-rules/", views.limits_trend, name="limits_trend"),
    path("schedules/", plan_views.schedule_list, name="schedule_list"),
    path("schedules/<int:pk>/", plan_views.schedule_detail, name="schedule_detail"),
    path("schedules/<int:pk>/end/", plan_views.schedule_end, name="schedule_end"),
    path("schedules/<int:pk>/missed/", plan_views.missed_record, name="missed_record"),
    path("routes/", plan_views.route_list, name="route_list"),
    path("routes/new/", plan_views.route_new, name="route_new"),
    path("routes/<int:pk>/", plan_views.route_detail, name="route_detail"),
    path("routes/<int:pk>/points/new/", plan_views.stop_add, name="stop_add"),
    path(
        "routes/<int:pk>/points/<int:stop_pk>/remove/",
        plan_views.stop_remove,
        name="stop_remove",
    ),
    path("routes/<int:pk>/order/", plan_views.route_order, name="route_order"),
    path("routes/<int:pk>/retire/", plan_views.route_retire, name="route_retire"),
    path("routes/<int:pk>/log/", plan_views.route_log, name="route_log"),
    path("samples/", views.sample_list, name="sample_list"),
    path("samples/new/", views.sample_new, name="sample_new"),
    path("samples/<int:pk>/", views.sample_detail, name="sample_detail"),
    path("samples/<int:pk>/readings/", views.readings_record, name="readings_record"),
    path(
        "samples/<int:pk>/readings/<int:reading_pk>/correct/",
        views.reading_correct,
        name="reading_correct",
    ),
    path("samples/<int:pk>/review/", views.sample_review, name="sample_review"),
    path("samples/<int:pk>/isolates/new/", isolate_views.isolate_new, name="isolate_new"),
    path("isolates/", isolate_views.isolate_list, name="isolate_list"),
    path("isolates/<int:pk>/", isolate_views.isolate_detail, name="isolate_detail"),
    path(
        "isolates/<int:pk>/identify/",
        isolate_views.identification_record,
        name="identification_record",
    ),
    path(
        "isolates/<int:pk>/review/",
        isolate_views.identification_review,
        name="identification_review",
    ),
    path("excursions/", views.excursion_list, name="excursion_list"),
    path("trend-alerts/", views.trend_list, name="trend_list"),
    path("investigations/", views.investigation_list, name="investigation_list"),
    path("investigations/new/", views.investigation_new, name="investigation_new"),
    path("investigations/<int:pk>/", views.investigation_detail, name="investigation_detail"),
    path(
        "investigations/<int:pk>/excursions/",
        views.investigation_excursions,
        name="investigation_excursions",
    ),
    path(
        "investigations/<int:pk>/findings/",
        views.investigation_findings,
        name="investigation_findings",
    ),
    path(
        "investigations/<int:pk>/conclude/",
        views.investigation_conclude,
        name="investigation_conclude",
    ),
]
