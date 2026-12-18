from django.urls import path

from . import views

app_name = "cleaning"

urlpatterns = [
    path("", views.plan_list, name="plan_list"),
    path("plans/new/", views.plan_new, name="plan_new"),
    path("plans/<int:pk>/", views.plan_detail, name="plan_detail"),
    path("plans/<int:pk>/versions/new/", views.version_draft, name="version_draft"),
    path("plans/<int:pk>/verifications/new/", views.verification_new, name="verification_new"),
    path("versions/<int:pk>/", views.version_detail, name="version_detail"),
    path("versions/<int:pk>/change/", views.version_change, name="version_change"),
    path("versions/<int:pk>/locations/new/", views.location_add, name="location_add"),
    path("versions/<int:pk>/approve/", views.version_approve, name="version_approve"),
    path("locations/<int:pk>/residues/new/", views.residue_add, name="residue_add"),
    path("<str:kind>/<int:pk>/remove/", views.line_remove, name="line_remove"),
    path("verifications/", views.verification_list, name="verification_list"),
    path("verifications/<int:pk>/", views.verification_detail, name="verification_detail"),
    path("verifications/<int:pk>/samples/new/", views.sample_new, name="sample_new"),
    path("verifications/<int:pk>/visual/", views.visual_record, name="visual_record"),
    path(
        "verifications/<int:pk>/conclude/",
        views.verification_conclude,
        name="verification_conclude",
    ),
    path("samples/<int:pk>/", views.sample_detail, name="sample_detail"),
]
