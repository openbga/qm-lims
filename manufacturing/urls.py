from django.urls import path

from . import views

app_name = "manufacturing"
urlpatterns = [
    path("", views.batch_list, name="list"),
    path("new/", views.batch_new, name="new"),
    path("<int:pk>/", views.detail, name="detail"),
    path("<int:pk>/material/", views.add, {"shipment": False}, name="material"),
    path("<int:pk>/shipment/", views.add, {"shipment": True}, name="shipment"),
    path("links/<int:pk>/correct/", views.revise, {"withdraw": False}, name="correct"),
    path("links/<int:pk>/withdraw/", views.revise, {"withdraw": True}, name="withdraw"),
]
