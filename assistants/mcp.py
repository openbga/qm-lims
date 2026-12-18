"""The MCP endpoint: Streamable HTTP of protocol revision 2026-07-28, stateless and read only.

Each POST carries one JSON-RPC request with its protocol version in the body's ``_meta`` and the
mirrored headers (https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/
streamable-http). There is no session and no initialize handshake: a client of an earlier,
handshake-based revision receives the list of supported versions and nothing else. The tools
themselves (assistants.lookups) are given to ``answer`` for each call; this module reads and
writes nothing.
"""

import base64
import binascii
import json
from importlib import metadata

from django.http import HttpResponse, JsonResponse

PROTOCOL_VERSION = "2026-07-28"
SUPPORTED_VERSIONS = [PROTOCOL_VERSION]
META_VERSION = "io.modelcontextprotocol/protocolVersion"

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603
HEADER_MISMATCH = -32020
UNSUPPORTED_VERSION = -32022

WHO_AM_I = {
    "name": "who_am_i",
    "title": "Who am I",
    "description": (
        "Name the OpenBGA QM LIMS account this assistant acts for and its laboratory roles. "
        "Read only: nothing is changed or signed."
    ),
    "inputSchema": {"type": "object", "additionalProperties": False},
    "outputSchema": {
        "type": "object",
        "properties": {
            "username": {"type": "string"},
            "name": {"type": "string"},
            "roles": {"type": "array", "items": {"type": "string"}},
            "assistant": {"type": "string"},
        },
        "required": ["username", "name", "roles", "assistant"],
        "additionalProperties": False,
    },
    "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
}


class Offered:
    """A tool offered on one call: its definition and run(arguments) -> structured facts."""

    def __init__(self, definition, run):
        self.definition, self.run = definition, run


class BadArguments(Exception):
    """The argument values of a tool call do not match its input schema: a tool execution
    error, which the model can correct (revision 2026-07-28, Tools, Error Handling)."""


class NotFound(Exception):
    """The record asked for does not exist or the person may not open it: one answer for both."""


def _version():
    try:
        return metadata.version("openbga-qm-lims")
    except metadata.PackageNotFoundError:
        return "0"


class Refused(Exception):
    """A request the endpoint answers with an error, and the refusal it records. With
    ``result``, the error is a tool execution error the model can correct (a result with
    ``isError``) rather than a JSON-RPC error."""

    def __init__(self, status, code, message, refusal, *, data=None, request_id=None, result=None):
        super().__init__(message)
        self.status, self.code, self.refusal, self.data = status, code, refusal, data
        self.request_id, self.result = request_id, result

    def response(self):
        if self.result is not None:
            return reply({"jsonrpc": "2.0", "id": self.request_id, "result": self.result})
        error = {"code": self.code, "message": str(self)}
        if self.data is not None:
            error["data"] = self.data
        body = {"jsonrpc": "2.0", "error": error}
        if self.request_id is not None:
            body["id"] = self.request_id
        return reply(body, status=self.status)


def reply(body, status=200):
    response = JsonResponse(body, status=status)
    response["Cache-Control"] = "no-store"
    return response


def header_value(raw):
    """A mirrored header value, decoded from the Base64 sentinel form when it uses it."""
    if raw.startswith("=?base64?") and raw.endswith("?=") and len(raw) >= 11:
        try:
            return base64.b64decode(raw[9:-2], validate=True).decode()
        except binascii.Error, UnicodeDecodeError:
            return None
    return raw


def parse(request):
    """The JSON-RPC message, checked against the mirrored headers. Raises Refused."""
    try:
        message = json.loads(request.body)
    except ValueError, UnicodeDecodeError:
        raise Refused(400, PARSE_ERROR, "Parse error", "invalid_request") from None
    if (
        not isinstance(message, dict)
        or message.get("jsonrpc") != "2.0"
        or not isinstance(message.get("method"), str)
        or not isinstance(message.get("params", {}), dict)
    ):
        raise Refused(400, INVALID_REQUEST, "Invalid request", "invalid_request")
    request_id = message.get("id")
    if request_id is not None and (
        isinstance(request_id, bool) or not isinstance(request_id, (str, int))
    ):
        raise Refused(400, INVALID_REQUEST, "Invalid request id", "invalid_request")
    method = message["method"]
    params = message.get("params", {})
    if method == "initialize":
        # A client of a handshake-based revision: name the versions this server speaks.
        raise Refused(
            400,
            UNSUPPORTED_VERSION,
            "Unsupported protocol version",
            "unsupported_version",
            data={
                "supported": SUPPORTED_VERSIONS,
                "requested": str(params.get("protocolVersion") or ""),
            },
            request_id=request_id,
        )
    header = request.headers.get("MCP-Protocol-Version")
    if not header:
        raise Refused(
            400,
            HEADER_MISMATCH,
            "Header mismatch: MCP-Protocol-Version header is missing",
            "invalid_request",
            request_id=request_id,
        )
    if header not in SUPPORTED_VERSIONS:
        raise Refused(
            400,
            UNSUPPORTED_VERSION,
            "Unsupported protocol version",
            "unsupported_version",
            data={"supported": SUPPORTED_VERSIONS, "requested": header},
            request_id=request_id,
        )
    meta = params.get("_meta")
    body_version = meta.get(META_VERSION) if isinstance(meta, dict) else None
    if body_version != header:
        raise Refused(
            400,
            HEADER_MISMATCH,
            "Header mismatch: MCP-Protocol-Version header does not match the body",
            "invalid_request",
            request_id=request_id,
        )
    if request.headers.get("Mcp-Method") != method:
        raise Refused(
            400,
            HEADER_MISMATCH,
            "Header mismatch: Mcp-Method header does not match the body",
            "invalid_request",
            request_id=request_id,
        )
    if method == "tools/call":
        raw = request.headers.get("Mcp-Name")
        if raw is None or header_value(raw) != params.get("name"):
            raise Refused(
                400,
                HEADER_MISMATCH,
                "Header mismatch: Mcp-Name header does not match the body",
                "invalid_request",
                request_id=request_id,
            )
    return message


def operation_of(message):
    method = message.get("method", "")
    if method == "tools/call":
        name = message.get("params", {}).get("name")
        return f"tools/call {name}" if isinstance(name, str) else method
    return method


def tool_error(text):
    return {"resultType": "complete", "content": [{"type": "text", "text": text}], "isError": True}


def answer(message, tools):
    """The result of one valid request, or Refused for an unknown method or tool. ``tools``: the
    tools offered on this call (name -> Offered), bound to the person by the caller."""
    method, params, request_id = message["method"], message.get("params", {}), message.get("id")
    if method == "server/discover":
        result = {
            "resultType": "complete",
            "supportedVersions": SUPPORTED_VERSIONS,
            "capabilities": {"tools": {}},
            "_meta": {
                "io.modelcontextprotocol/serverInfo": {
                    "name": "openbga-qm-lims",
                    "title": "OpenBGA QM LIMS",
                    "version": _version(),
                }
            },
            "instructions": (
                "Read only access to OpenBGA QM LIMS as the person who connected you. Nothing "
                "is changed or signed through this server."
            ),
        }
    elif method == "tools/list":
        result = {"resultType": "complete", "tools": [t.definition for t in tools.values()]}
    elif method == "tools/call":
        name = params.get("name")
        if name not in tools:
            raise Refused(
                200,
                INVALID_PARAMS,
                f"Unknown tool: {name}",
                "unknown_method",
                request_id=request_id,
            )
        arguments = params.get("arguments")
        arguments = {} if arguments is None else arguments
        if not isinstance(arguments, dict):
            # Fails the CallToolRequest schema itself: a protocol error.
            raise Refused(
                200,
                INVALID_PARAMS,
                f"{name} takes its arguments as an object",
                "invalid_request",
                request_id=request_id,
            )
        try:
            facts = tools[name].run(arguments)
        except BadArguments as error:
            raise Refused(
                200,
                INVALID_PARAMS,
                str(error),
                "invalid_request",
                request_id=request_id,
                result=tool_error(str(error)),
            ) from None
        except NotFound as error:
            result = tool_error(str(error))
        else:
            result = {
                "resultType": "complete",
                "content": [{"type": "text", "text": json.dumps(facts)}],
                "structuredContent": facts,
                "isError": False,
            }
    else:
        raise Refused(
            404, METHOD_NOT_FOUND, "Method not found", "unknown_method", request_id=request_id
        )
    return reply({"jsonrpc": "2.0", "id": request_id, "result": result})


def accepted():
    return HttpResponse(status=202)
