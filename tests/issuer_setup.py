"""Explicit prerequisite for journeys which sign a certificate."""

import pytest


@pytest.fixture
def approved_issuer(django_user_model):
    from reporting.issuer import seed_synthetic
    from reporting.tests.conftest import PIN, make_user

    return seed_synthetic(
        make_user(django_user_model, "issuer-author", "quality"),
        make_user(django_user_model, "issuer-approver", "quality"),
        PIN,
    )
