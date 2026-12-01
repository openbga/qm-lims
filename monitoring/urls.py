from django.urls import path

from . import views

app_name = "monitoring"

urlpatterns = [
    path("", views.point_list, name="point_list"),
    path("new/", views.point_new, name="point_new"),
    path("<int:pk>/", views.point_detail, name="point_detail"),
    path("<int:pk>/retire/", views.point_retire, name="point_retire"),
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
    path("excursions/", views.excursion_list, name="excursion_list"),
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
