"""Synthetic contract fixtures standing in for approved catalog specification snapshots.

These payloads are illustrative test data, not validated methods, compendial limits or segment
requirements. Replace them by configuring ANALYTICAL_REQUIREMENT_PROVIDER once approved
specification/method revisions are published. ``SyntheticBench`` likewise stands in for the
laboratory bench checks and is only for explicit test overrides of ANALYTICAL_BENCH.
"""

import copy
import datetime
import itertools

from django.core.exceptions import ValidationError
from django.db import connection
from django.utils import timezone

from core import stage_tests

from .contracts import (
    SCHEMA,
    SCHEMA_V2,
    SCHEMA_V3,
    SCHEMA_V4,
    SCHEMA_V5,
    SCHEMA_V6,
    SCHEMA_V7,
    WorkRefused,
)

UNIT = "% label claim"
METHODS = {
    "SYN-HPLC": {
        "code": "SYN-HPLC",
        "revision": 1,
        "requires_batch": True,
        "qc_checks": [
            {
                "code": "blank",
                "name": "Reagent blank",
                "unit": UNIT,
                "lower_limit": None,
                "upper_limit": "0.05",
            },
            {
                "code": "control",
                "name": "Control standard recovery",
                "unit": "%",
                "lower_limit": "98.0",
                "upper_limit": "102.0",
            },
        ],
    },
    "SYN-IR": {"code": "SYN-IR", "revision": 1, "requires_batch": False, "qc_checks": []},
    "SYN-KF": {"code": "SYN-KF", "revision": 1, "requires_batch": False, "qc_checks": []},
    "SYN-MICRO": {"code": "SYN-MICRO", "revision": 1, "requires_batch": False, "qc_checks": []},
    # Seven-key methods: resource requirements and an optional calculation.
    "SYN-UV": {
        "code": "SYN-UV",
        "revision": 3,
        "requires_batch": False,
        "qc_checks": [],
        "requires_equipment": True,
        "requires_reagent": True,
        "calculation": {
            "formula": "sample_abs / standard_abs * standard_conc / sample_conc * 100",
            "inputs": [
                {"code": "sample_abs", "name": "Sample absorbance", "unit": "AU"},
                {"code": "standard_abs", "name": "Standard absorbance", "unit": "AU"},
                {"code": "standard_conc", "name": "Standard concentration", "unit": "mg/mL"},
                {"code": "sample_conc", "name": "Sample concentration", "unit": "mg/mL"},
            ],
            "unit": UNIT,
            "decimals": 2,
        },
    },
    "SYN-KF-BENCH": {
        "code": "SYN-KF-BENCH",
        "revision": 2,
        "requires_batch": False,
        "qc_checks": [],
        "requires_equipment": True,
        "requires_reagent": False,
        "calculation": None,
    },
    "SYN-LC-BENCH": {
        "code": "SYN-LC-BENCH",
        "revision": 1,
        "requires_batch": True,
        "qc_checks": [
            {
                "code": "control",
                "name": "Control standard recovery",
                "unit": "%",
                "lower_limit": "98.0",
                "upper_limit": "102.0",
            },
        ],
        "requires_equipment": True,
        "requires_reagent": True,
        "calculation": None,
    },
    # Eight-key methods: a seven-key method that reads its instrument's export file.
    "SYN-UV-FILE": {
        "code": "SYN-UV-FILE",
        "revision": 1,
        "requires_batch": False,
        "qc_checks": [],
        "requires_equipment": True,
        "requires_reagent": False,
        "calculation": {
            "formula": "sample_abs / standard_abs * standard_conc / sample_conc * 100",
            "inputs": [
                {"code": "sample_abs", "name": "Sample absorbance", "unit": "AU"},
                {"code": "standard_abs", "name": "Standard absorbance", "unit": "AU"},
                {"code": "standard_conc", "name": "Standard concentration", "unit": "mg/mL"},
                {"code": "sample_conc", "name": "Sample concentration", "unit": "mg/mL"},
            ],
            "unit": UNIT,
            "decimals": 2,
        },
        "file_import": {
            "schema": "oq.file-import/1",
            "source": "Synthetic UV spectrometer result export",
            "delimiter": "comma",
            "decimal": "point",
            "encoding": "utf-8",
            "header_row": 2,
            "id_column": "Sample ID",
            "filter_column": "Wavelength",
            "filter_value": "254 nm",
            "columns": [
                {"field": "sample_abs", "column": "Sample Abs"},
                {"field": "standard_abs", "column": "Std Abs"},
            ],
        },
    },
    # A seven-key method whose results are counted on agar plates (oq.test-requirement/5).
    "SYN-TAMC": {
        "code": "SYN-TAMC",
        "revision": 1,
        "requires_batch": False,
        "qc_checks": [],
        "requires_equipment": False,
        "requires_reagent": True,
        "calculation": None,
        "plate_count": {
            "schema": "oq.plate-count/1",
            "medium": "Synthetic casein soya bean digest agar",
            "plates": 2,
            "count_limit": 250,
            "temperature_low": "30",
            "temperature_high": "35",
            "min_hours": 72,
            "max_hours": 120,
        },
    },
    # The same with the weighted mean of food methods (oq.plate-count/2): plates with 15 to 300
    # colonies, read 46 to 50 hours after they go in.
    "SYN-APC": {
        "code": "SYN-APC",
        "revision": 1,
        "requires_batch": False,
        "qc_checks": [],
        "requires_equipment": False,
        "requires_reagent": True,
        "calculation": None,
        "plate_count": {
            "schema": "oq.plate-count/2",
            "rule": "weighted",
            "medium": "Synthetic plate count agar",
            "plates": 2,
            "count_low": 15,
            "count_high": 300,
            "temperature_low": "30",
            "temperature_high": "35",
            "min_hours": 46,
            "max_hours": 50,
        },
    },
    # A most probable number (oq.plate-count/2, rule mpn): tubes of a synthetic broth at
    # least 3 at each dilution, read 46 to 50 hours after they go in.
    "SYN-MPN": {
        "code": "SYN-MPN",
        "revision": 1,
        "requires_batch": False,
        "qc_checks": [],
        "requires_equipment": False,
        "requires_reagent": True,
        "calculation": None,
        "plate_count": {
            "schema": "oq.plate-count/2",
            "rule": "mpn",
            "medium": "Synthetic lauryl sulfate tryptose broth",
            "plates": 3,
            "temperature_low": "34",
            "temperature_high": "36",
            "min_hours": 46,
            "max_hours": 50,
        },
    },
    "SYN-DISS": {"code": "SYN-DISS", "revision": 1, "requires_batch": False, "qc_checks": []},
    "SYN-CU": {"code": "SYN-CU", "revision": 1, "requires_batch": False, "qc_checks": []},
    "SYN-MV": {"code": "SYN-MV", "revision": 1, "requires_batch": False, "qc_checks": []},
    # Hard capsules: each unit's net mass, the gross mass less the emptied shell, in mg.
    "SYN-MV-CAP": {
        "code": "SYN-MV-CAP",
        "revision": 1,
        "requires_batch": False,
        "qc_checks": [],
        "requires_equipment": False,
        "requires_reagent": False,
        "calculation": {
            "formula": "gross - shell",
            "inputs": [
                {"code": "gross", "name": "Gross mass of the capsule", "unit": "mg"},
                {"code": "shell", "name": "Mass of the emptied shell", "unit": "mg"},
            ],
            "unit": "mg",
            "decimals": 1,
        },
    },
    "SYN-DT": {"code": "SYN-DT", "revision": 1, "requires_batch": False, "qc_checks": []},
    "SYN-DT-EC": {"code": "SYN-DT-EC", "revision": 1, "requires_batch": False, "qc_checks": []},
    "SYN-AQL": {"code": "SYN-AQL", "revision": 1, "requires_batch": False, "qc_checks": []},
    "SYN-DISS-ER": {
        "code": "SYN-DISS-ER",
        "revision": 1,
        "requires_batch": False,
        "qc_checks": [],
    },
    "SYN-KF-FILE": {
        "code": "SYN-KF-FILE",
        "revision": 1,
        "requires_batch": False,
        "qc_checks": [],
        "requires_equipment": False,
        "requires_reagent": False,
        "calculation": None,
        "file_import": {
            "schema": "oq.file-import/1",
            "source": "Synthetic titrator determination export",
            "delimiter": "semicolon",
            "decimal": "comma",
            "encoding": "windows-1252",
            "header_row": 1,
            "id_column": "Probe",
            "filter_column": "",
            "filter_value": "",
            "columns": [{"field": "value", "column": "Wasser %"}],
        },
    },
}
SPECIFICATIONS = {
    "identity": {
        "source": "fixture:SYN-SPEC-IDENTITY@1",
        "test_code": "identity",
        "name": "Identity match ratio",
        "unit": "ratio",
        "lower_limit": "0.90",
        "upper_limit": "1.10",
        "replicates": 1,
        "reporting_decimals": 2,
        "replicate_limits": True,
        "max_retests": 1,
        "method": "SYN-IR",
    },
    "assay": {
        "source": "fixture:SYN-SPEC-ASSAY@1",
        "test_code": "assay",
        "name": "Assay",
        "unit": UNIT,
        "lower_limit": "95.0",
        "upper_limit": "105.0",
        "replicates": 2,
        "reporting_decimals": 1,
        "replicate_limits": True,
        "max_retests": 2,
        "method": "SYN-HPLC",
    },
    "water": {
        "source": "fixture:SYN-SPEC-WATER@1",
        "test_code": "water",
        "name": "Water content",
        "unit": "% w/w",
        "lower_limit": None,
        "upper_limit": "0.50",
        "replicates": 1,
        "reporting_decimals": 2,
        "replicate_limits": True,
        "max_retests": 1,
        "method": "SYN-KF",
    },
}


# oq.test-requirement/2 shapes: a count, an exclusive numeric limit and qualitative results.
SPECIFICATIONS_V2 = {
    # The assay of a representative sample in % of label claim: the assay result A of mass
    # variation.
    "assay_lc": {
        "source": "fixture:SYN-SPEC-ASSAY-LC@1",
        "test_code": "assay_lc",
        "name": "Assay",
        "result_type": "numeric",
        "unit": "% of label claim",
        "lower_limit": "95.0",
        "upper_limit": "105.0",
        "lower_inclusive": True,
        "upper_inclusive": True,
        "expected_result": None,
        "criterion": "",
        "replicates": 2,
        "reporting_decimals": 1,
        "replicate_limits": False,
        "max_retests": 1,
        "method": "SYN-CU",
    },
    "tamc": {
        "source": "fixture:SYN-SPEC-TAMC@1",
        "test_code": "tamc",
        "name": "Total aerobic microbial count",
        "result_type": "count",
        "unit": "CFU/g",
        "lower_limit": None,
        "upper_limit": "1000",
        "lower_inclusive": True,
        "upper_inclusive": True,
        "expected_result": None,
        "criterion": "",
        "replicates": 2,
        "reporting_decimals": 0,
        "replicate_limits": True,
        "max_retests": 1,
        "method": "SYN-MICRO",
    },
    "impurity": {
        "source": "fixture:SYN-SPEC-IMPURITY@1",
        "test_code": "impurity",
        "name": "Single unspecified impurity",
        "result_type": "numeric",
        "unit": "%",
        "lower_limit": None,
        "upper_limit": "0.10",
        "lower_inclusive": True,
        "upper_inclusive": False,
        "expected_result": None,
        "criterion": "",
        "replicates": 1,
        "reporting_decimals": 2,
        "replicate_limits": True,
        "max_retests": 1,
        "method": "SYN-KF",
    },
    "pathogen": {
        "source": "fixture:SYN-SPEC-PATHOGEN@1",
        "test_code": "pathogen",
        "name": "Synthetic pathogen screen",
        "result_type": "qualitative",
        "unit": "",
        "lower_limit": None,
        "upper_limit": None,
        "lower_inclusive": True,
        "upper_inclusive": True,
        "expected_result": "absent",
        "criterion": "Absent in 25 g",
        "replicates": 2,
        "reporting_decimals": None,
        "replicate_limits": True,
        "max_retests": 1,
        "method": "SYN-MICRO",
    },
    "appearance": {
        "source": "fixture:SYN-SPEC-APPEARANCE@1",
        "test_code": "appearance",
        "name": "Appearance",
        "result_type": "qualitative",
        "unit": "",
        "lower_limit": None,
        "upper_limit": None,
        "lower_inclusive": True,
        "upper_inclusive": True,
        "expected_result": "conforms",
        "criterion": "White crystalline powder",
        "replicates": 1,
        "reporting_decimals": None,
        "replicate_limits": True,
        "max_retests": 1,
        "method": "SYN-IR",
    },
}


# oq.test-requirement/3 shapes: the /2 keys with a seven-key method.
SPECIFICATIONS_V3 = {
    "uv_assay": {
        "source": "fixture:SYN-SPEC-UV-ASSAY@1",
        "test_code": "uv_assay",
        "name": "Assay by UV",
        "result_type": "numeric",
        "unit": UNIT,
        "lower_limit": "95.0",
        "upper_limit": "105.0",
        "lower_inclusive": True,
        "upper_inclusive": True,
        "expected_result": None,
        "criterion": "",
        "replicates": 2,
        "reporting_decimals": 1,
        "replicate_limits": True,
        "max_retests": 1,
        "method": "SYN-UV",
    },
    "kf_water": {
        "source": "fixture:SYN-SPEC-KF-WATER@1",
        "test_code": "kf_water",
        "name": "Water content by titration",
        "result_type": "numeric",
        "unit": "% w/w",
        "lower_limit": None,
        "upper_limit": "0.50",
        "lower_inclusive": True,
        "upper_inclusive": True,
        "expected_result": None,
        "criterion": "",
        "replicates": 1,
        "reporting_decimals": 2,
        "replicate_limits": True,
        "max_retests": 1,
        "method": "SYN-KF-BENCH",
    },
}


# oq.test-requirement/4 shapes: the /2 keys with an eight-key method.
SPECIFICATIONS_V4 = {
    "uv_file": {
        **SPECIFICATIONS_V3["uv_assay"],
        "source": "fixture:SYN-SPEC-UV-FILE@1",
        "test_code": "uv_file",
        "name": "Assay by UV, imported",
        "method": "SYN-UV-FILE",
    },
    "kf_file": {
        **SPECIFICATIONS_V3["kf_water"],
        "source": "fixture:SYN-SPEC-KF-FILE@1",
        "test_code": "kf_file",
        "name": "Water content, imported",
        "replicates": 2,
        "method": "SYN-KF-FILE",
    },
}


# oq.test-requirement/5 shapes: the /2 keys with a method that counts plates.
SPECIFICATIONS_V5 = {
    "plate_tamc": {
        "source": "fixture:SYN-SPEC-TAMC@1",
        "test_code": "plate_tamc",
        "name": "Total aerobic microbial count",
        "result_type": "count",
        "unit": "CFU/g",
        "lower_limit": None,
        "upper_limit": "2000",
        "lower_inclusive": True,
        "upper_inclusive": True,
        "expected_result": None,
        "criterion": "",
        "replicates": 1,
        "reporting_decimals": None,
        "replicate_limits": True,
        "max_retests": 1,
        "method": "SYN-TAMC",
    },
    "plate_apc": {
        "source": "fixture:SYN-SPEC-APC@1",
        "test_code": "plate_apc",
        "name": "Aerobic plate count",
        "result_type": "count",
        "unit": "CFU/g",
        "lower_limit": None,
        "upper_limit": "10000",
        "lower_inclusive": True,
        "upper_inclusive": True,
        "expected_result": None,
        "criterion": "",
        "replicates": 1,
        "reporting_decimals": None,
        "replicate_limits": True,
        "max_retests": 1,
        "method": "SYN-APC",
    },
    "mpn_coliform": {
        "source": "fixture:SYN-SPEC-MPN@1",
        "test_code": "mpn_coliform",
        "name": "Coliforms, most probable number",
        "result_type": "numeric",
        "unit": "MPN/g",
        "lower_limit": None,
        "upper_limit": "100",
        "lower_inclusive": True,
        "upper_inclusive": True,
        "expected_result": None,
        "criterion": "",
        "replicates": 1,
        "reporting_decimals": None,
        "replicate_limits": True,
        "max_retests": 1,
        "method": "SYN-MPN",
    },
    "plate_tamc_duplicate": {
        "source": "fixture:SYN-SPEC-TAMC@1",
        "test_code": "plate_tamc_duplicate",
        "name": "Total aerobic microbial count, two replicates",
        "result_type": "count",
        "unit": "CFU/g",
        "lower_limit": None,
        "upper_limit": "2000",
        "lower_inclusive": True,
        "upper_inclusive": True,
        "expected_result": None,
        "criterion": "",
        "replicates": 2,
        "reporting_decimals": 0,
        "replicate_limits": True,
        "max_retests": 1,
        "method": "SYN-TAMC",
    },
}


def _staged(code, name, kind, lower, upper, method="SYN-DISS"):
    """A dissolution line judged by a harmonised acceptance table, in percent."""
    from decimal import Decimal

    table = stage_tests.preset(
        kind,
        None if lower is None else Decimal(lower),
        None if upper is None else Decimal(upper),
        "%",
    )
    return {
        "source": f"fixture:SYN-SPEC-{code.upper()}@1",
        "test_code": code,
        "name": name,
        "result_type": "numeric",
        "unit": "%",
        "lower_limit": lower,
        "upper_limit": upper,
        "lower_inclusive": True,
        "upper_inclusive": True,
        "expected_result": None,
        "criterion": "",
        "replicates": 6,
        "reporting_decimals": 0,
        "replicate_limits": False,
        "max_retests": 1,
        "method": method,
        "stages": table,
    }


def _uniformity(code, name, method="SYN-CU"):
    """A content-uniformity line judged by the harmonised acceptance value (L1 = 15.0)."""
    from decimal import Decimal

    unit = "% of label claim"
    return {
        "source": f"fixture:SYN-SPEC-{code.upper()}@1",
        "test_code": code,
        "name": name,
        "result_type": "numeric",
        "unit": unit,
        "lower_limit": None,
        "upper_limit": "15.0",
        "lower_inclusive": True,
        "upper_inclusive": True,
        "expected_result": None,
        "criterion": "",
        "replicates": 10,
        "reporting_decimals": 1,
        "replicate_limits": False,
        "max_retests": 1,
        "method": method,
        "stages": stage_tests.preset(stage_tests.UNIFORMITY, None, Decimal("15.0"), unit),
    }


def _mass_variation(code, name, assay="assay_lc", method="SYN-MV"):
    """A line of uniformity of dosage units by mass variation: masses in mg, A from ``assay``."""
    from decimal import Decimal

    return {
        **_uniformity(code, name, method=method),
        "stages": stage_tests.preset(
            stage_tests.MASS_VARIATION,
            None,
            Decimal("15.0"),
            "% of label claim",
            mass_unit="mg",
            assay=assay,
        ),
    }


def _disintegration(code, name, criterion, method="SYN-DT"):
    """A disintegration line: a qualitative result expected to conform, judged by the harmonised
    table of units that conform (6 units, then 12 more, at least 16 of 18)."""
    return {
        "source": f"fixture:SYN-SPEC-{code.upper()}@1",
        "test_code": code,
        "name": name,
        "result_type": "qualitative",
        "unit": "",
        "lower_limit": None,
        "upper_limit": None,
        "lower_inclusive": True,
        "upper_inclusive": True,
        "expected_result": "conforms",
        "criterion": criterion,
        "replicates": 6,
        "reporting_decimals": None,
        "replicate_limits": False,
        "max_retests": 1,
        "method": method,
        "stages": stage_tests.preset(stage_tests.DISINTEGRATION, None, None, ""),
    }


def _inspection(code, name, accept, first=None, counts="items", sample=50):
    """A count judged by a plan of sampling by attributes: a single plan of ``sample`` units
    accepting with at most ``accept``, or with ``first`` (size, Ac1, Re1) a double plan whose
    second sample has ``sample`` units and whose count in both accepts with at most ``accept``."""
    return {
        "source": f"fixture:SYN-SPEC-{code.upper()}@1",
        "test_code": code,
        "name": name,
        "result_type": "count",
        "unit": "count",
        "lower_limit": None,
        "upper_limit": str(accept),
        "lower_inclusive": True,
        "upper_inclusive": True,
        "expected_result": None,
        "criterion": "",
        "replicates": 1,
        "reporting_decimals": None,
        "replicate_limits": False,
        "max_retests": 1,
        "method": "SYN-AQL",
        "stages": stage_tests.attribute_plan(counts, sample, accept, first),
    }


# oq.test-requirement/6 shapes: the /2 keys with an acceptance table in stages.
SPECIFICATIONS_V6 = {
    # An inspection by attributes of one sample of units, each class of nonconformity judged by
    # its own plan: major defects by a double plan, critical defects by a single plan with no
    # nonconforming unit accepted, and nonconformities counted where a unit can have several.
    "inspection_major": _inspection(
        "inspection_major", "Major defects, double sampling", 3, first=(50, 0, 3)
    ),
    "inspection_critical": _inspection(
        "inspection_critical", "Critical defects, single sampling", 0, sample=80
    ),
    "inspection_minor": _inspection(
        "inspection_minor", "Minor nonconformities", 5, counts="nonconformities", sample=20
    ),
    "inspection_file": {
        **_inspection("inspection_file", "Major defects, instrument file", 2, sample=80),
        "method": "SYN-KF-FILE",
    },
    # Two drug substances of one product, assayed in the same units by the same method: each
    # is judged by its own acceptance value.
    "content_uniformity": _uniformity("content_uniformity", "Uniformity of dosage units, A"),
    "content_uniformity_b": _uniformity("content_uniformity_b", "Uniformity of dosage units, B"),
    "content_uniformity_file": _uniformity(
        "content_uniformity_file", "Uniformity of dosage units, imported", method="SYN-KF-FILE"
    ),
    # Uniformity of dosage units by mass variation, the contents estimated from the masses and
    # the assay result of assay_lc: tablets weighed directly, capsules by gross less shell, and
    # a line whose assay line is not among the lot's requirements.
    "mass_variation": _mass_variation("mass_variation", "Uniformity of dosage units by mass"),
    "mass_variation_capsule": _mass_variation(
        "mass_variation_capsule", "Uniformity of capsules by mass", method="SYN-MV-CAP"
    ),
    "mass_variation_orphan": _mass_variation(
        "mass_variation_orphan", "Uniformity by mass, assay not required", assay="assay_other"
    ),
    "disintegration": _disintegration(
        "disintegration", "Disintegration", "Disintegrates within 15 minutes in water at 37 °C"
    ),
    # The two fluids of an enteric-coated test by one method, each on its own units: none
    # disintegrates in the first fluid, then each disintegrates in the second.
    "disintegration_fluid_1": _disintegration(
        "disintegration_fluid_1",
        "Disintegration, 1st fluid",
        "Not disintegrated after 120 minutes in the 1st fluid",
        method="SYN-DT-EC",
    ),
    "disintegration_fluid_2": _disintegration(
        "disintegration_fluid_2",
        "Disintegration, 2nd fluid",
        "Disintegrates within 60 minutes in the 2nd fluid",
        method="SYN-DT-EC",
    ),
    "dissolution": _staged(
        "dissolution", "Dissolution, 30 minutes", stage_tests.IMMEDIATE, "80", None
    ),
    # Two time points of one extended-release test, on the same dosage units (one method).
    "dissolution_er": _staged(
        "dissolution_er",
        "Dissolution, 4 hours",
        stage_tests.EXTENDED,
        "20",
        "40",
        method="SYN-DISS-ER",
    ),
    "dissolution_er_8h": _staged(
        "dissolution_er_8h",
        "Dissolution, 8 hours",
        stage_tests.EXTENDED,
        "80",
        None,
        method="SYN-DISS-ER",
    ),
    "dissolution_file": {
        **_staged(
            "dissolution_file",
            "Dissolution, imported",
            stage_tests.IMMEDIATE,
            "80",
            None,
            method="SYN-KF-FILE",
        ),
    },
}


def _with_uncertainty(
    code, name, rule, uncertainty, low, high, decimals=1, replicates=2, each=True, band=None
):
    """A numeric line that states the laboratory's expanded uncertainty and its decision rule;
    ``band`` (r, w) adds a guard band other than U."""
    rule_data = {
        "rule": rule,
        "uncertainty": uncertainty,
        "coverage_factor": "2",
        "basis": "Uncertainty budget UB-SYN-1 rev 2",
    }
    if band:
        rule_data.update(multiplier=band[0], guard_band=band[1])
    return {
        "source": "fixture:syn-spec@v1",
        "test_code": code,
        "name": name,
        "result_type": "numeric",
        "unit": UNIT,
        "lower_limit": low,
        "upper_limit": high,
        "lower_inclusive": True,
        "upper_inclusive": True,
        "expected_result": None,
        "criterion": "",
        "replicates": replicates,
        "reporting_decimals": decimals,
        "replicate_limits": each,
        "max_retests": 1,
        "method": "SYN-KF",
        "decision_rule": rule_data,
    }


# oq.test-requirement/7 shapes: the /2 keys with a decision rule and the laboratory's expanded
# uncertainty U at the limits.
SPECIFICATIONS_V7 = {
    # Guarded acceptance: 95.0 to 105.0 with U = 0.8 accepts from 95.8 to 104.2.
    "assay_guarded": _with_uncertainty(
        "assay_guarded", "Assay, guarded acceptance", "guarded", "0.8", "95.0", "105.0"
    ),
    # Guarded acceptance of an upper limit only, judged on the mean of two replicates.
    "impurity_guarded": _with_uncertainty(
        "impurity_guarded",
        "Largest impurity, guarded acceptance",
        "guarded",
        "0.03",
        None,
        "0.50",
        decimals=2,
        each=False,
    ),
    # Simple acceptance with U stated: the limits are not moved.
    "assay_simple_u": _with_uncertainty(
        "assay_simple_u", "Assay, simple acceptance", "simple", "0.8", "95.0", "105.0"
    ),
    # Guarded acceptance with w = 1.5 U = 1.2: accepts from 96.2 to 103.8.
    "assay_guarded_wide": _with_uncertainty(
        "assay_guarded_wide",
        "Assay, guarded acceptance, w = 1.5 U",
        "guarded",
        "0.8",
        "95.0",
        "105.0",
        band=("1.5", "1.2"),
    ),
    # A non-binary statement with w = U = 0.8: a pass from 95.8 to 104.2, a conditional pass up
    # to the limits, a conditional fail up to 94.2 and 105.8, a fail beyond.
    "assay_non_binary": _with_uncertainty(
        "assay_non_binary",
        "Assay, non-binary statement",
        "non_binary",
        "0.8",
        "95.0",
        "105.0",
        band=("1", "0.8"),
    ),
}


def requirement_payload(code):
    if code in SPECIFICATIONS_V7:
        spec = SPECIFICATIONS_V7[code]
        payload = {**copy.deepcopy(spec), "schema": SCHEMA_V7}
    elif code in SPECIFICATIONS_V6:
        spec = SPECIFICATIONS_V6[code]
        payload = {**copy.deepcopy(spec), "schema": SCHEMA_V6}
    elif code in SPECIFICATIONS_V5:
        spec = SPECIFICATIONS_V5[code]
        payload = {**copy.deepcopy(spec), "schema": SCHEMA_V5}
    elif code in SPECIFICATIONS_V4:
        spec = SPECIFICATIONS_V4[code]
        payload = {**copy.deepcopy(spec), "schema": SCHEMA_V4}
    elif code in SPECIFICATIONS_V3:
        spec = SPECIFICATIONS_V3[code]
        payload = {**copy.deepcopy(spec), "schema": SCHEMA_V3}
    elif code in SPECIFICATIONS_V2:
        spec = SPECIFICATIONS_V2[code]
        payload = {**copy.deepcopy(spec), "schema": SCHEMA_V2}
    elif code in SPECIFICATIONS:
        spec = SPECIFICATIONS[code]
        payload = {
            **copy.deepcopy(spec),
            "schema": SCHEMA,
            "result_type": "numeric",
            "bounds": "inclusive",
        }
    else:
        return None
    payload["method"] = copy.deepcopy(METHODS[spec["method"]])
    return payload


class FixtureProvider:
    """Requirement provider interface: requirements(lot) and methods()."""

    def requirements(self, lot):
        """Map each code required by the lot's rule revision to a payload, or None if missing."""
        return {code: requirement_payload(code) for code in lot.rules.policy["required_tests"]}

    def methods(self):
        return [copy.deepcopy(m) for m in METHODS.values() if m["requires_batch"]]


# Synthetic bench: id -> (identifier, name, status). Only "in service" equipment and "released"
# lots are fit for use.
EQUIPMENT = {
    1: ("SYN-BAL-01", "Analytical balance", "in service"),
    2: ("SYN-UV-01", "UV spectrometer", "in service"),
    3: ("SYN-UV-02", "UV spectrometer", "out of service"),
    4: ("SYN-INC-01", "Incubator 30-35 °C", "in service"),
}
REAGENTS = {
    1: ("SYN-RS-001", "Reference standard", "released"),
    2: ("SYN-RS-002", "Reference standard", "expired"),
}
# Synthetic contract laboratories: id -> (code, name, location, approval status). The approved
# one is approved for every method, for reports dated within the last CONTRACT_WINDOW days.
CONTRACT_LABORATORIES = {
    1: ("SYN-CL-01", "Synthetic Contract Analytics", "Synthetic City", "approved"),
    2: ("SYN-CL-02", "Synthetic Outside Laboratory", "Synthetic Town", "revoked"),
}
CONTRACT_WINDOW = 30
BENCH_LOG = []  # (call, details) in call order, for tests of lock order and refusal audit
UNQUALIFIED = set()  # usernames the synthetic bench treats as not qualified
_USES = itertools.count(1)


class SyntheticBench:
    """Bench interface for explicit test overrides only; never a deployment default.

    Every analyst is qualified unless listed in UNQUALIFIED; equipment must be in service and
    reagent or standard lots released.
    """

    def choices(self, method_code=None, method_revision=None):
        return {
            "equipment": [(pk, f"{a} {n} · {st}") for pk, (a, n, st) in EQUIPMENT.items()],
            "reagents": [(pk, f"{i} {n} · {st}") for pk, (i, n, st) in REAGENTS.items()],
        }

    def lock_actor(self, actor):
        if not connection.in_atomic_block:
            raise RuntimeError("lock_actor needs the caller's transaction.")
        BENCH_LOG.append(("lock_actor", {"actor": actor.pk}))

    def authorize(
        self,
        *,
        actor,
        method_code,
        test_code,
        context_type,
        context_id,
        equipment_ids,
        reagent_ids,
        reason,
        method_revision=None,
    ):
        if not connection.in_atomic_block:
            raise RuntimeError("authorize needs the caller's transaction.")
        BENCH_LOG.append(
            (
                "authorize",
                {
                    "method_code": method_code,
                    "method_revision": method_revision,
                    "test_code": test_code,
                    "context_type": context_type,
                    "context_id": context_id,
                    "equipment_ids": list(equipment_ids),
                    "reagent_ids": list(reagent_ids),
                    "reason": reason,
                },
            )
        )
        if set(equipment_ids) - set(EQUIPMENT) or set(reagent_ids) - set(REAGENTS):
            raise ValidationError("Unknown equipment or reagent lot.")
        refusals = []
        if actor.get_username() in UNQUALIFIED:
            refusals.append(
                {
                    "subject": actor.get_username(),
                    "reasons": [f"No approved, current qualification for “{method_code}”."],
                }
            )
        for pk in equipment_ids:
            asset, _, status = EQUIPMENT[pk]
            if status != "in service":
                refusals.append({"subject": asset, "reasons": [f"Equipment is {status}."]})
        for pk in reagent_ids:
            identifier, _, status = REAGENTS[pk]
            if status != "released":
                refusals.append({"subject": identifier, "reasons": [f"Lot is {status}."]})
        if refusals:
            raise WorkRefused(refusals)
        return {
            "policy": "synthetic-test-fixture",
            "user": actor.pk,
            "activity": method_code,
            "qualification": None,
            "equipment": [
                {"id": pk, "asset_id": EQUIPMENT[pk][0], "use": next(_USES)} for pk in equipment_ids
            ],
            "reagents": [
                {"id": pk, "identifier": REAGENTS[pk][0], "use": next(_USES)} for pk in reagent_ids
            ],
        }

    # No synthetic instrument has a data connection: every value is typed.

    def connections(self):
        return {}

    def connection(self, connection_id):
        return None

    def current_connections(self, equipment_ids):
        return {}

    def record_refusal(
        self, *, actor, method_code, test_code, context_type, context_id, refusals, reason
    ):
        BENCH_LOG.append(
            (
                "record_refusal",
                {
                    "in_transaction": connection.in_atomic_block,
                    "actor": actor.pk,
                    "method_code": method_code,
                    "test_code": test_code,
                    "context_type": context_type,
                    "context_id": context_id,
                    "refusals": refusals,
                    "reason": reason,
                },
            )
        )

    def contract_choices(self, method_code):
        return [
            (pk, f"{code} · {name} · {status}")
            for pk, (code, name, _, status) in CONTRACT_LABORATORIES.items()
        ]

    def authorize_contract(
        self,
        *,
        actor,
        laboratory_id,
        method_code,
        test_code,
        context_type,
        context_id,
        report_number,
        report_date,
    ):
        if not connection.in_atomic_block:
            raise RuntimeError("authorize_contract needs the caller's transaction.")
        BENCH_LOG.append(
            (
                "authorize_contract",
                {
                    "laboratory_id": laboratory_id,
                    "method_code": method_code,
                    "test_code": test_code,
                    "context_type": context_type,
                    "context_id": context_id,
                    "report_number": report_number,
                    "report_date": report_date.isoformat(),
                },
            )
        )
        if laboratory_id not in CONTRACT_LABORATORIES:
            raise ValidationError("The selected contract laboratory does not exist.")
        code, name, location, status = CONTRACT_LABORATORIES[laboratory_id]
        today = timezone.localdate()
        start = today - datetime.timedelta(days=CONTRACT_WINDOW)
        if status != "approved":
            raise WorkRefused(
                [{"subject": code, "reasons": [f"The approval for “{method_code}” is {status}."]}]
            )
        if not start <= report_date <= today:
            raise WorkRefused(
                [
                    {
                        "subject": code,
                        "reasons": [
                            f"No approval for method “{method_code}” covers a report dated "
                            f"{report_date.isoformat()}."
                        ],
                    }
                ]
            )
        return {
            "policy": "synthetic-test-fixture",
            "laboratory": {"id": laboratory_id, "code": code, "name": name, "location": location},
            "approval": {
                "id": laboratory_id,
                "method_code": method_code,
                "valid_from": start.isoformat(),
                "valid_until": today.isoformat(),
                "evidence_ref": "QAG-SYN-001 rev 1",
            },
            "report": {"number": report_number, "date": report_date.isoformat()},
            "use": next(_USES),
        }

    def record_contract_refusal(
        self,
        *,
        actor,
        laboratory_id,
        method_code,
        test_code,
        context_type,
        context_id,
        report_number,
        report_date,
        refusals,
        reason,
    ):
        BENCH_LOG.append(
            (
                "record_contract_refusal",
                {
                    "in_transaction": connection.in_atomic_block,
                    "actor": actor.pk,
                    "laboratory_id": laboratory_id,
                    "method_code": method_code,
                    "test_code": test_code,
                    "context_type": context_type,
                    "context_id": context_id,
                    "report_number": report_number,
                    "report_date": report_date.isoformat(),
                    "refusals": refusals,
                    "reason": reason,
                },
            )
        )

    def contract_notice(self, evidence):
        return ""


class SyntheticHoldingTimes:
    """Holding-time source for explicit test overrides only; never a deployment default.

    ``TIMES`` maps (method code, revision) to a frozen ``holding_time``."""

    TIMES = {}

    def holding_times(self, versions):
        return {key: self.TIMES[key] for key in versions if key in self.TIMES}
