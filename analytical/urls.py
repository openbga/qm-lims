from django.urls import path

from . import imports, plates, rawdata, readings, views

app_name = "analytical"
urlpatterns = [
    path("", views.test_list, name="test_list"),
    path("lot/<int:pk>/", views.lot_testing, name="lot_testing"),
    path("tests/<int:pk>/", views.test_detail, name="test_detail"),
    path("tests/<int:pk>/observations/new/", views.observation_new, name="observation_new"),
    path("observations/<int:pk>/correct/", views.observation_correct, name="observation_correct"),
    path("tests/<int:pk>/contract-result/", views.contract_result, name="contract_result"),
    path("tests/<int:pk>/batch/", views.test_batch, name="test_batch"),
    path("tests/<int:pk>/return/", views.test_return, name="test_return"),
    path("tests/<int:pk>/review/", views.test_review, name="test_review"),
    path("tests/<int:pk>/not-completed/", views.test_not_completed, name="test_not_completed"),
    path("batches/", views.batch_list, name="batch_list"),
    path("batches/new/", views.batch_new, name="batch_new"),
    path("batches/<int:pk>/", views.batch_detail, name="batch_detail"),
    path("batches/<int:pk>/qc/<slug:code>/", views.qc_record, name="qc_record"),
    path("qc/<int:pk>/correct/", views.qc_correct, name="qc_correct"),
    path("batches/<int:pk>/reject/", views.batch_reject, name="batch_reject"),
    path("investigations/", views.investigation_list, name="investigation_list"),
    path("investigations/<int:pk>/", views.investigation_detail, name="investigation_detail"),
    path("investigations/<int:pk>/entries/new/", views.entry_new, name="entry_new"),
    path("investigations/<int:pk>/escalate/", views.escalate, name="escalate"),
    path("investigations/<int:pk>/authorize/", views.authorize, name="authorize"),
    path("investigations/<int:pk>/conclude/", views.conclude, name="conclude"),
    path(
        "investigations/<int:pk>/nonconformance/",
        views.investigation_nonconformance,
        name="investigation_nonconformance",
    ),
    path("tests/<int:pk>/raw-files/new/", rawdata.raw_file_new, name="raw_file_new"),
    path("raw-files/<int:pk>/download/", rawdata.raw_file_download, name="raw_file_download"),
    path("tests/<int:pk>/import/", imports.import_new, name="import_new"),
    path("tests/<int:pk>/import/<int:file_pk>/", imports.import_file, name="import_file"),
    path("tests/<int:pk>/readings/", readings.instrument_read, name="instrument_read"),
    path("tests/<int:pk>/plates/new/", plates.plates_new, name="plates_new"),
    path("plates/<int:pk>/read/", plates.plates_read, name="plates_read"),
    path("plates/<int:pk>/set-aside/", plates.plates_set_aside, name="plates_set_aside"),
    path("observations/<int:pk>/colonies/", plates.plates_correct, name="plates_correct"),
]
