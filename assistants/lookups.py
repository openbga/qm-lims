"""The tools an assistant may call: ``who_am_i`` always, and look-ups in groups an administrator
switches on in the signed settings (``AssistantAccess.lookups``).

Each look-up applies the access rule of the staff page that shows the same record, and a record
the person may not open answers exactly as one that does not exist. A look-up only reads: it
returns the fields its definition declares and nothing it reaches signs or changes a record.
"""

from collections.abc import Callable
from dataclasses import dataclass

from django.core.exceptions import PermissionDenied
from django.urls import reverse

from . import mcp

READ_ONLY = {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}

# Look-up groups as the settings, the change form and the approval page name them.
GROUPS = {
    "lots": "Lots: the number, QC state and staff page of a lot named by its exact number",
    "samples": (
        "Samples: the reference, handling state, lot number and staff page of a lot sample "
        "named by its exact reference"
    ),
}

LOT_NUMBER_LENGTH = 80  # quality.Lot.number
LOT_NOT_FOUND = "Not found: no lot you may open has this exact number."
SAMPLE_REFERENCE_LENGTH = 80  # quality.Sample.reference
SAMPLE_NOT_FOUND = "Not found: no sample you may open has this exact reference."

FIND_LOT = {
    "name": "find_lot",
    "title": "Find a lot",
    "description": (
        "Look up one material lot by its exact lot number and return the number, its recorded "
        "QC state and the address of its staff page, where the person signs in to see the "
        "lot's current holds and dates before acting. A state of Released describes the "
        "laboratory's signed QC decision. Read only: nothing is changed or signed."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "number": {
                "type": "string",
                "minLength": 1,
                "maxLength": LOT_NUMBER_LENGTH,
                "description": "The exact lot number, as written on the lot.",
            }
        },
        "required": ["number"],
        "additionalProperties": False,
    },
    "outputSchema": {
        "type": "object",
        "properties": {
            "number": {"type": "string"},
            "qc_state": {"type": "string"},
            "url": {"type": "string"},
        },
        "required": ["number", "qc_state", "url"],
        "additionalProperties": False,
    },
    "annotations": READ_ONLY,
}


FIND_SAMPLE = {
    "name": "find_sample",
    "title": "Find a sample",
    "description": (
        "Look up one lot sample by its exact sample reference and return the reference, its "
        "handling state in the laboratory (not received, awaiting quality assessment, received, "
        "rejected on receipt or disposed of), the number of its lot and the address of its "
        "staff page, where the person signs in to see its receipt, custody and use before "
        "acting. Read only: nothing is changed or signed."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "reference": {
                "type": "string",
                "minLength": 1,
                "maxLength": SAMPLE_REFERENCE_LENGTH,
                "description": "The exact sample reference, as written on the sample.",
            }
        },
        "required": ["reference"],
        "additionalProperties": False,
    },
    "outputSchema": {
        "type": "object",
        "properties": {
            "reference": {"type": "string"},
            "state": {"type": "string"},
            "lot_number": {"type": "string"},
            "url": {"type": "string"},
        },
        "required": ["reference", "state", "lot_number", "url"],
        "additionalProperties": False,
    },
    "annotations": READ_ONLY,
}


@dataclass(frozen=True)
class Call:
    """What a tool may know about the call: who it acts for and where the staff pages are."""

    connection: object
    roles: frozenset
    site: str  # scheme://host of this installation, for links to staff pages

    @property
    def user(self):
        return self.connection.user


@dataclass(frozen=True)
class Tool:
    definition: dict
    group: str  # "" for a tool every connection has
    run: Callable[[Call, dict], dict]


def who_am_i(call, arguments):
    if arguments:
        raise mcp.BadArguments("who_am_i takes no arguments")
    user = call.user
    return {
        "username": user.get_username(),
        "name": user.get_full_name() or user.get_username(),
        "roles": sorted(call.roles),
        "assistant": call.connection.client_name,
    }


def exact(arguments, tool, name, length, what, not_found):
    """The one string argument ``name`` of ``tool``, 1 to ``length`` characters, or BadArguments.
    A value no identifier can hold answers as not found before it reaches PostgreSQL."""
    value = arguments.get(name)
    if set(arguments) != {name} or not isinstance(value, str) or not 1 <= len(value) <= length:
        raise mcp.BadArguments(
            f"{tool} takes one argument, {name}: the exact {what} (1 to {length} characters)"
        )
    if "\x00" in value or any(0xD800 <= ord(c) <= 0xDFFF for c in value):
        raise mcp.NotFound(not_found)  # PostgreSQL refuses these in text
    return value


def find_lot(call, arguments):
    number = exact(arguments, "find_lot", "number", LOT_NUMBER_LENGTH, "lot number", LOT_NOT_FOUND)
    from quality import views as lot_pages
    from quality.models import Lot

    try:
        lot_pages.access(call.user)  # the rule of the staff lot page
    except PermissionDenied:
        raise mcp.NotFound(LOT_NOT_FOUND) from None
    lot = Lot.objects.filter(number=number).only("pk", "number", "state").first()
    if lot is None:
        raise mcp.NotFound(LOT_NOT_FOUND)
    return {
        "number": lot.number,
        "qc_state": lot.get_state_display(),
        "url": call.site + reverse("quality:lot_detail", args=[lot.pk]),
    }


def find_sample(call, arguments):
    reference = exact(
        arguments,
        "find_sample",
        "reference",
        SAMPLE_REFERENCE_LENGTH,
        "sample reference",
        SAMPLE_NOT_FOUND,
    )
    from catalog import web as staff_pages
    from quality.models import Sample
    from sampling import receipts

    try:
        # The rule of the staff sample page, given the call in place of a request: it reads
        # only .user. Should it ever read more, the call fails loudly rather than skip a check.
        staff_pages.read_access(call)
    except PermissionDenied:
        raise mcp.NotFound(SAMPLE_NOT_FOUND) from None
    sample = (
        Sample.objects.filter(reference=reference)
        .select_related("lot")
        .only("pk", "reference", "lot__number")
        .first()
    )
    if sample is None:
        raise mcp.NotFound(SAMPLE_NOT_FOUND)
    label, _tone = receipts.State.LABELS[receipts.state(sample)]
    return {
        "reference": sample.reference,
        "state": label,
        "lot_number": sample.lot.number,
        "url": call.site + reverse("sampling:sample_detail", args=[sample.pk]),
    }


TOOLS = {
    tool.definition["name"]: tool
    for tool in (
        Tool(mcp.WHO_AM_I, "", who_am_i),
        Tool(FIND_LOT, "lots", find_lot),
        Tool(FIND_SAMPLE, "samples", find_sample),
    )
}


def offered(groups, call):
    """The tools of this call: every connection's, and those of the groups switched on, each
    bound to the call as mcp.answer expects."""
    return {
        name: mcp.Offered(tool.definition, lambda arguments, run=tool.run: run(call, arguments))
        for name, tool in TOOLS.items()
        if not tool.group or tool.group in groups
    }
