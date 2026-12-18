"""The Lab Ops inbound API projection and transport."""

import hashlib
import json
import re
from urllib.parse import urlsplit

import requests
from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.urls import reverse
from django.views.decorators.debug import sensitive_variables

CREATE = "/api/v1/nonconformances/"
CAPABILITIES = "/api/v1/capabilities/"
SEVERITIES = (("minor", "Minor"), ("major", "Major"), ("critical", "Critical"))
UNAVAILABLE = "Lab Ops is unavailable for new requests. Enter a reference by hand when available."
HTTPS = URLValidator(schemes=["https"])
# How long pages reuse the last capability answer for an address.
CAPABILITY_SECONDS = 60
FAILURES = {
    401: "Lab Ops did not accept the connection token (401).",
    403: "The Lab Ops token cannot open nonconformances (403).",
    404: "The Lab Ops nonconformance module is unavailable (404).",
    409: "Lab Ops reported an idempotency conflict (409). Contact your administrator.",
    429: "Lab Ops rate limit reached (429).",
}


def _address(url):
    """Validate an HTTPS address before parsing or using it."""
    HTTPS(url)
    parts = urlsplit(url)
    if not url.startswith("https://") or parts.username is not None or parts.port == 0:
        raise ValueError("An HTTPS address without credentials is required.")
    return parts


def base(url):
    try:
        parts = _address(url)
    except ValidationError, ValueError:
        return ""
    if parts.query or parts.fragment or parts.path not in ("", "/") or len(url) > 400:
        return ""
    return url.rstrip("/")


def endpoint():
    return base(settings.LAB_OPS_BASE_URL)


def qm_origin():
    return base(settings.LAB_OPS_QM_BASE_URL)


@sensitive_variables()
def _call(method, url, *, key=None, body=None):
    headers = {"Authorization": f"Bearer {settings.LAB_OPS_TOKEN}"}
    if key is not None:
        headers.update({"Content-Type": "application/json", "Idempotency-Key": str(key)})
    # The bearer goes only to the configured HTTPS origin. No ambient proxy, netrc or redirect.
    with requests.Session() as session:
        session.trust_env = False
        with session.request(
            method,
            url,
            headers=headers,
            data=body,
            timeout=(3, 5),
            allow_redirects=False,
            stream=True,
        ) as response:
            if response.status_code not in (200, 201):
                return response.status_code, {}
            raw = bytearray()
            for chunk in response.iter_content(chunk_size=8193):
                raw.extend(chunk)
                if len(raw) > 8192:
                    raise ValueError("Oversized response.")
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError("Expected an object.")
            return response.status_code, data


def _capability_key(host):
    return "nonconformances.lab_ops.enabled:" + hashlib.sha256(host.encode()).hexdigest()


def enabled(*, fresh=False):
    """Whether the connection can open nonconformances.

    Pages that only offer the request reuse the last answer for the address for a minute, so
    opening them neither waits for Lab Ops every time nor spends the token's request budget,
    which delivery shares. A service about to save a request asks again (``fresh``).
    """
    host = endpoint()
    if not (host and settings.LAB_OPS_TOKEN and qm_origin()):
        return False
    key = _capability_key(host)
    if not fresh and (known := cache.get(key)) is not None:
        return known
    answer = _capable(host)
    cache.set(key, answer, CAPABILITY_SECONDS)
    return answer


def _capable(host):
    try:
        status, data = _call("GET", host + CAPABILITIES)
    except OSError, ValueError, requests.RequestException:
        return False
    modules = data.get("modules")
    scopes = data.get("scopes")
    return (
        status == 200
        and isinstance(modules, dict)
        and modules.get("nonconformance") is True
        and isinstance(scopes, list)
        and "nc.open" in scopes
    )


def _text(value, limit):
    return " ".join(str(value).replace("\x00", "").split())[:limit].strip()


def _investigation(subject, step):
    test = subject.test
    lot = test.source_lot
    result = test.reportable_with_unit or "No reportable result"
    # The local trigger may quote individual readings. Send its cause as a summary.
    if test.not_completed_record.get("outside_limits"):
        trigger = "Readings outside limits before the test could be completed"
    elif "in QC-failed batch" in subject.trigger:
        trigger = "Readings outside limits in a QC-failed batch"
    else:
        trigger = "Result outside the approved acceptance criteria"
    spec = test.judged_spec or test.spec
    return (
        "Out-of-specification investigation",
        f"{subject.label}: {test.test_code}",
        [
            *(
                [f"Material: {lot.material}", f"Lot: {lot.number}"]
                if lot is not None
                else [f"Equipment: {test.subject_number}", f"Sample: {test.material_text}"]
            ),
            f"Result: {result}",
            f"Limits: {spec.acceptance}",
            f"Phase: {subject.get_phase_display()}",
            f"Trigger: {trigger}",
            f"Requested: {step.label}",
        ],
        "analytical:investigation_detail",
    )


def _assessment(subject, step):
    from impact.services import source_label

    lots = {}
    items = subject.items.exclude(decision="not_affected").select_related(
        "lot",
        "study__lot",
        "report__lot",
        "test__lot",
        "test__pull__study__lot",
        "test__reassessment__lot",
    )
    for item in items:
        if item.test_id:
            lot = item.test.source_lot
            if lot is None:  # a cleaning sample's test belongs to no lot
                continue
        else:
            lot = item.lot or (item.study or item.report).lot
        lots[lot.number] = lot.material
    details = [
        f"Cause: {subject.get_cause_display()} {source_label(subject)}".strip(),
        f"Period of concern: {subject.period_from} to {subject.period_until}",
        f"Phase: {subject.get_state_display()}",
        f"Trigger: {step.label}",
    ]
    for lot, material in list(lots.items())[:10]:
        details.append(f"Lot: {lot} / Material: {material}")
    if len(lots) > 10:
        details.append(f"More lots are listed on {subject.label}.")
    return "Impact assessment", subject.title, details, "impact:detail"


def body_for(subject, actor, step, severity):
    qm_base = qm_origin()
    if not qm_base or severity not in dict(SEVERITIES):
        raise ValidationError("Choose a proposed severity for a configured Lab Ops connection.")
    projection = (
        _investigation if subject._meta.label_lower == "analytical.investigation" else _assessment
    )
    kind, title, details, route = projection(subject, step)
    description = [f"{kind}: {subject.label}", *details]
    address = qm_base + reverse(route, args=[subject.pk])
    if len(address) > 500:
        raise ValidationError("The Lab Ops link back is too long.")
    return json.dumps(
        {
            "title": _text(title, 160),
            "description": "\n".join(_text(line, 500) for line in description)[:4000].rstrip(),
            "source": "internal",
            "severity": severity,
            "area": "Quality control",
            "raised_by": _text(actor.get_full_name() or actor.get_username(), 120),
            "reference": {
                "record_type": "other",
                "identifier": subject.label,
                "url": address,
            },
        },
        ensure_ascii=True,
        separators=(",", ":"),
    )


def _origin(parts):
    return parts.hostname, parts.port or 443


@sensitive_variables()
def deliver(item):
    """Return a validated receipt or a fixed refusal with a retry decision."""
    if not settings.LAB_OPS_TOKEN or not endpoint():
        return "", "", "The Lab Ops connection is not configured.", True
    if item.endpoint != endpoint():
        return "", "", "The configured Lab Ops address differs from the request's address.", True
    try:
        status, data = _call(
            "POST", item.endpoint + CREATE, key=item.key, body=item.body.encode("ascii")
        )
        if status == 201:
            number, link = data.get("number"), data.get("url")
            if (
                isinstance(number, str)
                and re.fullmatch(r"NC-[0-9]{1,57}", number)
                and isinstance(link, str)
                and len(link) <= 500
                and settings.LAB_OPS_TOKEN not in link
                and settings.LAB_OPS_TOKEN not in number
                and _origin(_address(link)) == _origin(_address(item.endpoint))
                and data.get("status") == "open"
            ):
                return number, link, "", False
            raise ValueError("Invalid receipt.")
    except ValueError, ValidationError:
        return "", "", "Lab Ops returned an invalid response.", True
    except OSError, requests.RequestException:
        return "", "", "Lab Ops did not respond. Delivery will be retried.", True
    if status in FAILURES:
        return "", "", FAILURES[status], status != 409
    if 500 <= status < 600:
        return "", "", f"Lab Ops returned a server error ({status}).", True
    return "", "", f"Lab Ops refused the request ({status}). Contact your administrator.", False


def configured():
    """Local settings only. Opening a record or a queue never makes a network request."""
    return bool(endpoint() and qm_origin() and settings.LAB_OPS_TOKEN)


@sensitive_variables()
def read_status(item):
    """GET the delivered number using nc.read. Never retain the response or its CAPA links."""
    from .models import LabOpsState

    if (
        not configured()
        or item.endpoint != endpoint()
        or not re.fullmatch(r"NC-[0-9]{1,57}", item.number)
    ):
        return None
    try:
        code, data = _call("GET", f"{item.endpoint}{CREATE}{item.number}/")
    except OSError, ValueError, RecursionError, requests.RequestException:
        return None
    status = data.get("status")
    if code == 200 and data.get("number") == item.number and status in LabOpsState.values:
        return status
    return None
