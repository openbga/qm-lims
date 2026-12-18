from django.urls import path

from . import views

app_name = "planning"
urlpatterns = [
    path("", views.work_list, name="work_list"),
    path("plan/", views.plan, name="plan"),
    path("tests/<int:pk>/take/", views.take, name="take"),
    path("workload/", views.workload, name="workload"),
    path("reminders/", views.reminders, name="reminders"),
    path("figures/", views.figures, name="figures"),
    path("figures/tests/", views.reviewed, name="reviewed"),
    path("figures/lots-and-investigations/", views.quality_figures, name="quality_figures"),
    path("figures/lots/", views.decided_lots, name="decided_lots"),
    path("figures/oos-results/", views.oos_results, name="oos_results"),
    path("figures/investigations/", views.investigation_figures, name="investigation_figures"),
    path("figures/calibrations/", views.calibration_figures, name="calibration_figures"),
    path("targets/", views.targets, name="targets"),
    path("targets/change/", views.targets_change, name="targets_change"),
    path("targets/thresholds/", views.thresholds_change, name="thresholds_change"),
]
