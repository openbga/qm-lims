from django.urls import path

from . import review_views, views

app_name = "validation"
urlpatterns = [
    path("", views.use_list, name="use_list"),
    path("intended-use/new/", views.use_new, name="use_new"),
    path("intended-use/<int:pk>/", views.use_detail, name="use_detail"),
    path("intended-use/<int:pk>/accept/", views.use_accept, name="use_accept"),
    path("intended-use/<int:pk>/withdraw/", views.use_withdraw, name="use_withdraw"),
    path("rehearsals/", views.rehearsal_list, name="rehearsal_list"),
    path("rehearsals/new/", views.rehearsal_new, name="rehearsal_new"),
    path("rehearsals/<int:pk>/", views.rehearsal_detail, name="rehearsal_detail"),
    path("rehearsals/<int:pk>/files/new/", views.rehearsal_file_new, name="rehearsal_file_new"),
    path("rehearsals/files/<int:pk>/", views.rehearsal_file, name="rehearsal_file"),
    path("rehearsals/<int:pk>/accept/", views.rehearsal_accept, name="rehearsal_accept"),
    path("rehearsals/<int:pk>/withdraw/", views.rehearsal_withdraw, name="rehearsal_withdraw"),
    path("reviews/", review_views.review_list, name="review_list"),
    path("reviews/findings/", review_views.finding_list, name="finding_list"),
    path("reviews/new/", review_views.review_new, name="review_new"),
    path("reviews/<int:pk>/", review_views.review_detail, name="review_detail"),
    path(
        "reviews/<int:pk>/events/<slug:category>/",
        review_views.review_events,
        name="review_events",
    ),
    path(
        "reviews/<int:pk>/accounts/<int:account>/decide/",
        review_views.review_decide,
        name="review_decide",
    ),
    path(
        "reviews/<int:pk>/findings/new/",
        review_views.review_finding_new,
        name="review_finding_new",
    ),
    path("reviews/<int:pk>/conclude/", review_views.review_conclude, name="review_conclude"),
    path("reviews/<int:pk>/cancel/", review_views.review_cancel, name="review_cancel"),
    path("reviews/findings/<int:pk>/close/", review_views.finding_close, name="finding_close"),
    path(
        "reviews/findings/<int:pk>/withdraw/",
        review_views.finding_withdraw,
        name="finding_withdraw",
    ),
]
