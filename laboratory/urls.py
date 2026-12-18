from django.urls import path

from . import (
    check_views,
    consumable_views,
    contract_views,
    growth_views,
    reagent_files,
    requalification_views,
    stock_item_views,
    stock_views,
    views,
    work_views,
)

app_name = "laboratory"
urlpatterns = [
    path("", views.overview, name="overview"),
    path("equipment/", views.equipment_list, name="equipment_list"),
    path("equipment/new/", views.equipment_new, name="equipment_new"),
    path("equipment/<int:pk>/", views.equipment_detail, name="equipment_detail"),
    path("equipment/<int:pk>/identity/", work_views.equipment_identity, name="equipment_identity"),
    path("equipment/<int:pk>/work/new/", work_views.equipment_work_new, name="equipment_work_new"),
    path(
        "equipment-work/<int:pk>/", work_views.equipment_work_detail, name="equipment_work_detail"
    ),
    path(
        "equipment-work/<int:pk>/correct/",
        work_views.equipment_work_correct,
        name="equipment_work_correct",
    ),
    path(
        "service-reports/<int:pk>/download/",
        work_views.service_report_download,
        name="service_report_download",
    ),
    path("equipment/<int:pk>/checks/new/", check_views.check_plan_new, name="check_plan_new"),
    path(
        "check-versions/<int:pk>/approve/",
        check_views.check_plan_approve,
        name="check_plan_approve",
    ),
    path("check-versions/<int:pk>/record/", check_views.check_new, name="check_new"),
    path("check-versions/<int:pk>/read/", check_views.check_read, name="check_read"),
    path("checks/<int:pk>/correct/", check_views.check_correct, name="check_correct"),
    path("equipment/<int:pk>/calibrations/new/", views.calibration_new, name="calibration_new"),
    path(
        "equipment/<int:pk>/out-of-service/",
        views.equipment_out_of_service,
        name="equipment_out_of_service",
    ),
    path("equipment/<int:pk>/return-to-service/", views.equipment_return, name="equipment_return"),
    path(
        "equipment/<int:pk>/connection/new/",
        views.equipment_connection_new,
        name="equipment_connection_new",
    ),
    path(
        "equipment/<int:pk>/connection/end/",
        views.equipment_connection_end,
        name="equipment_connection_end",
    ),
    path(
        "equipment/<int:equipment_pk>/qualifications/new/",
        views.qualification_new,
        name="equipment_qualification_new",
    ),
    path("calibrations/", views.calibration_list, name="calibration_list"),
    path("calibrations/<int:pk>/accept/", views.calibration_accept, name="calibration_accept"),
    path("qualifications/", views.qualification_list, name="qualification_list"),
    path("qualifications/new/", views.qualification_new, name="qualification_new"),
    path("qualifications/<int:pk>/", views.qualification_detail, name="qualification_detail"),
    path(
        "qualifications/<int:pk>/approve/",
        views.qualification_approve,
        name="qualification_approve",
    ),
    path(
        "qualifications/<int:pk>/revoke/", views.qualification_revoke, name="qualification_revoke"
    ),
    path("training/", views.training_list, name="training_list"),
    path("training/new/", views.training_new, name="training_new"),
    path("training/<int:pk>/", views.training_detail, name="training_detail"),
    path(
        "training/<int:pk>/acknowledge/",
        views.training_acknowledge,
        name="training_acknowledge",
    ),
    path("reagents/", views.reagent_list, name="reagent_list"),
    path("reagents/new/", views.reagent_new, name="reagent_new"),
    path("reagents/prepare/", views.reagent_prepare, name="reagent_prepare"),
    path("reagents/<int:pk>/", views.reagent_detail, name="reagent_detail"),
    path("reagents/<int:pk>/release/", views.reagent_release, name="reagent_release"),
    path("reagents/<int:pk>/reject/", views.reagent_reject, name="reagent_reject"),
    path("reagents/<int:pk>/open/", views.reagent_open, name="reagent_open"),
    path("reagents/<int:pk>/used-up/", views.reagent_used_up, name="reagent_used_up"),
    path("reagents/<int:pk>/stock/use/", stock_views.reagent_stock_use, name="reagent_stock_use"),
    path(
        "reagents/<int:pk>/stock/count/",
        stock_views.reagent_stock_count,
        name="reagent_stock_count",
    ),
    path(
        "reagents/<int:pk>/stock/reminder/",
        stock_views.reagent_stock_reminder,
        name="reagent_stock_reminder",
    ),
    path(
        "reagents/<int:pk>/stock-item/",
        stock_item_views.reagent_stock_item,
        name="reagent_stock_item",
    ),
    path("stock-items/", stock_item_views.stock_item_list, name="stock_item_list"),
    path("stock-items/new/", stock_item_views.stock_item_new, name="stock_item_new"),
    path("stock-items/<int:pk>/", stock_item_views.stock_item_detail, name="stock_item_detail"),
    path("stock-items/<int:pk>/edit/", stock_item_views.stock_item_edit, name="stock_item_edit"),
    path("consumables/", consumable_views.consumable_list, name="consumable_list"),
    path("consumables/new/", consumable_views.consumable_new, name="consumable_new"),
    path("consumables/<int:pk>/", consumable_views.consumable_detail, name="consumable_detail"),
    path("consumables/<int:pk>/use/", consumable_views.consumable_use, name="consumable_use"),
    path("consumables/<int:pk>/count/", consumable_views.consumable_count, name="consumable_count"),
    path(
        "consumables/<int:pk>/write-off/",
        consumable_views.consumable_write_off,
        name="consumable_write_off",
    ),
    path(
        "reagents/<int:pk>/standardize/",
        views.reagent_standardize,
        name="reagent_standardize",
    ),
    path(
        "reagents/<int:pk>/requalify/",
        requalification_views.reagent_requalify,
        name="reagent_requalify",
    ),
    path(
        "reagent-requalifications/<int:pk>/approve/",
        requalification_views.requalification_approve,
        name="requalification_approve",
    ),
    path(
        "reagent-requalifications/<int:pk>/withdraw/",
        requalification_views.requalification_withdraw,
        name="requalification_withdraw",
    ),
    path(
        "reagents/<int:pk>/growth-check/",
        growth_views.reagent_growth_check,
        name="reagent_growth_check",
    ),
    path(
        "reagent-growth-checks/<int:pk>/set-aside/",
        growth_views.growth_check_set_aside,
        name="growth_check_set_aside",
    ),
    path(
        "reagents/<int:pk>/certificates/new/",
        reagent_files.certificate_new,
        name="reagent_certificate_new",
    ),
    path(
        "reagent-certificates/<int:pk>/download/",
        reagent_files.certificate_download,
        name="reagent_certificate_download",
    ),
    path(
        "contract-laboratories/",
        contract_views.contract_laboratory_list,
        name="contract_laboratory_list",
    ),
    path(
        "contract-laboratories/new/",
        contract_views.contract_laboratory_new,
        name="contract_laboratory_new",
    ),
    path(
        "contract-laboratories/<int:pk>/",
        contract_views.contract_laboratory_detail,
        name="contract_laboratory_detail",
    ),
    path(
        "contract-laboratories/<int:pk>/approvals/new/",
        contract_views.contract_approval_new,
        name="contract_approval_new",
    ),
    path(
        "contract-approvals/<int:pk>/",
        contract_views.contract_approval_detail,
        name="contract_approval_detail",
    ),
    path(
        "contract-approvals/<int:pk>/approve/",
        contract_views.contract_approval_approve,
        name="contract_approval_approve",
    ),
    path(
        "contract-approvals/<int:pk>/revoke/",
        contract_views.contract_approval_revoke,
        name="contract_approval_revoke",
    ),
    path("uses/", views.use_list, name="use_list"),
    path("uses/new/", views.use_new, name="use_new"),
]
