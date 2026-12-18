from django.urls import path

from . import views

app_name = "worksheets"
urlpatterns = [
    path("", views.worksheet_list, name="list"),
    path("new/", views.new_worksheet, name="new"),
    path("plans/", views.plans, name="plans"),
    path("checklists/", views.checklist_list, name="checklists"),
    path("checklists/new/", views.new_checklist, name="checklist_new"),
    path("checklists/<int:pk>/", views.checklist, name="checklist"),
    path("checklists/<int:pk>/approve/", views.approve, name="approve"),
    path("<int:pk>/", views.detail, name="detail"),
    path("<int:pk>/entries/new/", views.entry, name="entry"),
    path("<int:pk>/entries/<int:entry_pk>/correct/", views.entry, name="correct"),
    path("<int:pk>/submit/", views.sign, {"action": "submit"}, name="submit"),
    path("<int:pk>/review/", views.sign, {"action": "review"}, name="review"),
    path("<int:pk>/return/", views.sign, {"action": "return"}, name="return"),
    path("<int:pk>/cancel/", views.sign, {"action": "cancel"}, name="cancel"),
]
