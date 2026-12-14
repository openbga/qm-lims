from django.urls import path

from . import comparison_views, qualification_views, views
from .models import Reconfirmation

app_name = "suppliers"
urlpatterns = [
    path("", views.supplier_list, name="list"),
    path(
        "comparisons/<int:pk>/lot/<int:lot_pk>/confirm/",
        comparison_views.decide,
        {"outcome": Reconfirmation.State.CONFIRMED},
        name="confirm",
    ),
    path(
        "comparisons/<int:pk>/lot/<int:lot_pk>/do-not-confirm/",
        comparison_views.decide,
        {"outcome": Reconfirmation.State.FAILED},
        name="do_not_confirm",
    ),
    path("new/", views.supplier_new, name="new"),
    path("<int:pk>/", views.supplier_detail, name="detail"),
    path(
        "<int:pk>/qualifications/new/",
        qualification_views.qualification_new,
        name="qualification_new",
    ),
    path(
        "qualifications/<int:pk>/",
        qualification_views.qualification_detail,
        name="qualification_detail",
    ),
    path(
        "qualifications/<int:pk>/approve/",
        qualification_views.qualification_approve,
        name="qualification_approve",
    ),
    path(
        "qualifications/<int:pk>/revoke/",
        qualification_views.qualification_revoke,
        name="qualification_revoke",
    ),
]
