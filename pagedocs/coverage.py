"""Which named routes must have page documentation.

Every named URL in the root URLconf is a documented page unless it is listed here. Keep the
exemptions few and explain each: they are endpoints that do not render a staff page in the
application shell.
"""

from django.urls import URLPattern, URLResolver, get_resolver

EXEMPT_NAMESPACES = {
    "admin": "Django admin renders its own documented interface outside the application shell.",
}
EXEMPT_NAMES = {
    "health": "JSON process health probe for the platform.",
    "ready": "JSON database readiness probe for the platform.",
    "login": "Entrance page outside the signed-in shell; the panel is not shown before sign-in.",
    "login_verify": "Second sign-in step, outside the signed-in shell like the entrance page.",
    "login_passkey": "Sign-in with a key alone, outside the signed-in shell like Sign in.",
    "login_sso": "Redirect to the organization's identity provider; renders no page.",
    "login_sso_callback": "Return from the identity provider; redirects without rendering a page.",
    "certificate_check": "Certificate check without an account, outside the signed-in shell; "
    "documented with the signed-in check (reporting-check.md).",
    "logout": "POST-only sign-out action; redirects without rendering a page.",
    "pagedocs:doc": "The documentation endpoint itself.",
    "core:lookup": "JSON options of the remote select (core/lookups.py); renders no page.",
    "core:preference": "POST-only save of a presentation preference (core/preferences.py).",
    "quality:dashboard": "The home address: redirects to the person's dashboard tab "
    "(quality-analyst-dashboard.md, quality-flow.md) without rendering a page.",
    "cleaning:sample_detail": "Redirects a cleaning sample (a scanned label) to its "
    "verification (cleaning-verification-detail.md) without rendering a page.",
    "planning:take": "POST-only: the Assign to me button of a work list row; documented with the "
    "work list (planning-work-list.md).",
    "analytical:test_start": "POST-only: the Record testing started button of the test page; "
    "redirects back to the test; documented with the test record (analytical-test-detail.md).",
    "laboratory:check_read": "POST-only JSON from the connected instrument on Record check.",
    "assistants:mcp": "The MCP endpoint for assistants: JSON-RPC over POST; renders no page "
    "(documented with Assistant access, assistants-access.md).",
    "assistants:token": "OAuth token endpoint for assistants: JSON; renders no page.",
    "assistants:protected_resource": "OAuth protected resource metadata (RFC 9728): JSON.",
    "assistants:protected_resource_root": "The same metadata at the root well-known address.",
    "assistants:server_metadata": "OAuth authorization server metadata (RFC 8414): JSON.",
    "analytical:instrument_read": "POST-only JSON: keeps a reading a connected balance or meter "
    "sent (analytical/readings.py); documented with the result pages that take readings.",
}

# Transitional backlog: namespaces where not every page is documented yet. Docs that do exist in
# these namespaces are still validated. Remove a namespace as soon as it is complete; the coverage
# test fails while a listed namespace has no undocumented page. Do not add to this list to bypass
# a missing doc for a page you are changing.
_BACKLOG = "Pages built before page documentation existed; not yet documented."
PENDING_NAMESPACES = dict.fromkeys((), _BACKLOG)

# The friendly layer (summary, Common tasks, Good to know) is being rolled out page by page.
# While this is False a doc may lack it; set it to True when every doc has it, and the coverage
# test then requires it (the test fails as a reminder once nothing is left to roll out).
FRIENDLY_LAYER_REQUIRED = True


def named_routes(patterns=None, namespace=""):
    """Yield ``namespace:name`` for every named URL pattern, including nested includes."""
    if patterns is None:
        patterns = get_resolver().url_patterns
    for entry in patterns:
        if isinstance(entry, URLResolver):
            nested = entry.namespace or ""
            full = ":".join(p for p in (namespace, nested) if p)
            yield from named_routes(entry.url_patterns, full)
        elif isinstance(entry, URLPattern) and entry.name:
            yield f"{namespace}:{entry.name}" if namespace else entry.name


def exempt(name):
    return name in EXEMPT_NAMES or name.split(":", 1)[0] in EXEMPT_NAMESPACES and ":" in name


def page_routes():
    """Named routes that are pages and should each be covered by one docs/pages file."""
    return sorted({name for name in named_routes() if not exempt(name)})


def pending(name):
    return ":" in name and name.split(":", 1)[0] in PENDING_NAMESPACES


def documented_routes():
    """Page routes that must already have a doc (pages outside the pending backlog)."""
    return [name for name in page_routes() if not pending(name)]
