"""A Lab Ops connection for tests that do not exercise the transport.

Sets the three connection settings and replaces ``nonconformances.lab_ops._call`` with a stand-in
that answers as the documented API does. The transport itself, with real HTTP framing, is tested
against a local server in ``analytical/tests/test_lab_ops_handoff.py``.
"""

from django.core.cache import cache

LAB = "https://lab.example.invalid"
QM = "https://qm.example.invalid"
SYSTEM = "OpenBGA Lab Ops"


class Connection:
    """What the stand-in received, and what it answers next."""

    def __init__(self):
        self.posts = []  # (idempotency key, body) of every creation request
        self.capability_calls = 0
        self.status = 201  # the status of the next creation request
        self.numbers = {}  # idempotency key -> the number first returned for it

    def number(self, key):
        return self.numbers.setdefault(str(key), f"NC-{125 + len(self.numbers):06d}")

    def link(self, number):
        return f"{LAB}/quality/nonconformances/{int(number[3:])}/"

    def call(self, method, url, *, key=None, body=None):
        if method == "GET":
            assert url == LAB + "/api/v1/capabilities/"
            self.capability_calls += 1
            return 200, {"modules": {"nonconformance": True}, "scopes": ["nc.open"]}
        assert url == LAB + "/api/v1/nonconformances/"
        self.posts.append((key, body))
        if self.status != 201:
            return self.status, {}
        number = self.number(key)
        return 201, {"number": number, "status": "open", "url": self.link(number)}


def connect(settings, monkeypatch):
    from nonconformances import lab_ops

    settings.LAB_OPS_BASE_URL = LAB
    settings.LAB_OPS_QM_BASE_URL = QM
    settings.LAB_OPS_TOKEN = "synthetic-lab-ops-token"
    cache.clear()  # the capability answer of an earlier test
    connection = Connection()
    monkeypatch.setattr(lab_ops, "_call", connection.call)
    return connection
