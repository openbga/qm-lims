import pytest

from manufacturing import services
from tests.receipts import on_site_receipt
from tests.test_lot_receipt import approved_rules, receive, staff

SOURCE = {"system": "SYN-Plant", "number": "SYN-BATCH-1"}
EVIDENCE = {"document": "SYN-USE-1", "version": "A", "reason": "Synthetic batch record"}


@pytest.fixture
def people(django_user_model):
    return staff(django_user_model)


@pytest.fixture
def lots(people):
    rules = approved_rules(people)
    return [receive(people, rules, on_site_receipt(), number=f"SYN-LOT-{n}") for n in (1, 2, 10)]


@pytest.fixture
def batch(people, lots):
    return services.record_batch(actor=people["quality"], lot=lots[0], **SOURCE, **EVIDENCE)
