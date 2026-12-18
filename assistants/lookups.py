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
}

LOT_NUMBER_LENGTH = 80  # quality.Lot.number
LOT_NOT_FOUND = "Not found: no lot you may open has this exact number."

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


def find_lot(call, arguments):
    number = arguments.get("number")
    if (
        set(arguments) != {"number"}
        or not isinstance(number, str)
        or not 1 <= len(number) <= LOT_NUMBER_LENGTH
    ):
        raise mcp.BadArguments(
            f"find_lot takes one argument, number: the exact lot number "
            f"(1 to {LOT_NUMBER_LENGTH} characters)"
        )
    if "\x00" in number or any(0xD800 <= ord(c) <= 0xDFFF for c in number):
        raise mcp.NotFound(LOT_NOT_FOUND)  # no lot number can hold these; PostgreSQL refuses them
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


TOOLS = {
    tool.definition["name"]: tool
    for tool in (
        Tool(mcp.WHO_AM_I, "", who_am_i),
        Tool(FIND_LOT, "lots", find_lot),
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
