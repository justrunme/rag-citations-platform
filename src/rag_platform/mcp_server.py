"""JSON-RPC 2.0 MCP server over stdio for retrieve and answer tools."""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, List, Optional, Sequence, TextIO, Tuple

from rag_platform.answering import build_answer
from rag_platform.ingest import default_corpus_dir, load_corpus
from rag_platform.policy import ACCESS_DENIED_REASON, AccessDeniedError, validate_caller
from rag_platform.retriever import Retriever

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "rag-citations-platform"
SERVER_VERSION = "0.1.0"
ACCESS_DENIED_MESSAGE = "Access denied: missing or unknown caller role"

TOOL_SCHEMAS = [
    {
        "name": "retrieve_docs",
        "description": (
            "Retrieve ranked corpus chunks visible to the supplied caller roles. "
            "Fail-closed: missing or unknown roles are denied."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query"},
                "caller_roles": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Caller roles used for document ACL checks",
                },
                "top_k": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 20,
                    "default": 5,
                },
            },
            "required": ["query", "caller_roles"],
        },
    },
    {
        "name": "answer_with_citations",
        "description": (
            "Return an extractive answer with citations for chunks visible to the caller. "
            "Fail-closed: missing or unknown roles are denied."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Question to answer"},
                "caller_roles": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Caller roles used for document ACL checks",
                },
                "top_k": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 20,
                    "default": 5,
                },
            },
            "required": ["query", "caller_roles"],
        },
    },
]


class MCPRuntime:
    def __init__(self) -> None:
        ingested = load_corpus(corpus_dir=default_corpus_dir())
        if not ingested.chunks:
            raise RuntimeError("ACL-tagged corpus index is empty")
        self.retriever = Retriever(ingested.chunks, backend="bm25")
        self.initialized = False


def _jsonrpc_result(request_id: Any, result: Any) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _jsonrpc_error(request_id: Any, code: int, message: str) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _tool_result(payload: Any, is_error: bool = False) -> Dict[str, Any]:
    if isinstance(payload, str):
        text = payload
    else:
        text = json.dumps(payload, indent=2)
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def _denied_tool_result() -> Dict[str, Any]:
    return _tool_result(
        {
            "error": ACCESS_DENIED_MESSAGE,
            "reason": ACCESS_DENIED_REASON,
            "results": [],
            "citations": [],
            "chunks": [],
        },
        is_error=True,
    )


def _parse_top_k(raw: Any) -> int:
    if raw is None:
        return 5
    try:
        top_k = int(raw)
    except (TypeError, ValueError):
        return 5
    if top_k < 1:
        return 1
    if top_k > 20:
        return 20
    return top_k


def _caller_roles_from_args(arguments: Dict[str, Any]) -> Optional[Sequence[str]]:
    if "caller_roles" not in arguments:
        return None
    roles = arguments.get("caller_roles")
    if roles is None:
        return None
    if isinstance(roles, str):
        return None
    if not isinstance(roles, list):
        return None
    return roles


def handle_initialize(runtime: MCPRuntime, params: Dict[str, Any]) -> Dict[str, Any]:
    requested = params.get("protocolVersion") if isinstance(params, dict) else None
    protocol = requested if isinstance(requested, str) and requested.strip() else PROTOCOL_VERSION
    runtime.initialized = True
    return {
        "protocolVersion": protocol,
        "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        "capabilities": {"tools": {}},
    }


def handle_tools_list() -> Dict[str, Any]:
    return {"tools": TOOL_SCHEMAS}


def handle_tools_call(runtime: MCPRuntime, params: Dict[str, Any]) -> Dict[str, Any]:
    name = params.get("name")
    arguments = params.get("arguments") or {}
    if not isinstance(arguments, dict):
        return _tool_result("tools/call arguments must be an object", is_error=True)

    caller_roles = _caller_roles_from_args(arguments)
    decision = validate_caller(caller_roles)
    if not decision.allowed:
        return _denied_tool_result()

    query = arguments.get("query")
    if not isinstance(query, str) or not query.strip():
        return _tool_result("query is required", is_error=True)
    top_k = _parse_top_k(arguments.get("top_k"))

    try:
        if name == "retrieve_docs":
            results = runtime.retriever.retrieve(
                query.strip(),
                top_k=top_k,
                caller_roles=decision.normalized_roles,
            )
            payload = {
                "query": query.strip(),
                "backend": runtime.retriever.backend,
                "results": [item.model_dump() for item in results],
            }
            return _tool_result(payload, is_error=False)
        if name == "answer_with_citations":
            answer = build_answer(
                query.strip(),
                runtime.retriever,
                top_k=top_k,
                caller_roles=decision.normalized_roles,
            )
            return _tool_result(answer.model_dump(), is_error=False)
    except AccessDeniedError:
        return _denied_tool_result()

    return _tool_result("unknown tool: {}".format(name), is_error=True)


def dispatch(runtime: MCPRuntime, message: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not isinstance(message, dict):
        return _jsonrpc_error(None, -32600, "invalid request")
    method = message.get("method")
    request_id = message.get("id", None)
    params = message.get("params") or {}
    if not isinstance(params, dict):
        params = {}

    is_notification = "id" not in message
    if method == "notifications/initialized":
        runtime.initialized = True
        return None
    if is_notification:
        return None
    if method == "initialize":
        return _jsonrpc_result(request_id, handle_initialize(runtime, params))
    if method == "tools/list":
        return _jsonrpc_result(request_id, handle_tools_list())
    if method == "tools/call":
        return _jsonrpc_result(request_id, handle_tools_call(runtime, params))
    if method == "ping":
        return _jsonrpc_result(request_id, {})
    return _jsonrpc_error(request_id, -32601, "method not found: {}".format(method))


def _read_message(stdin: TextIO) -> Tuple[Optional[Dict[str, Any]], str]:
    """Read one JSON-RPC message. Supports Content-Length frames and NDJSON."""
    header_or_line = stdin.readline()
    if header_or_line == "":
        return None, "eof"
    if header_or_line.lower().startswith("content-length:"):
        try:
            length = int(header_or_line.split(":", 1)[1].strip())
        except ValueError:
            return None, "parse"
        while True:
            line = stdin.readline()
            if line in ("", "\n", "\r\n"):
                break
        body = stdin.read(length)
        try:
            payload = json.loads(body)
        except json.JSONDecodeError:
            return None, "parse"
        return payload, "content-length"

    stripped = header_or_line.strip()
    if not stripped:
        return _read_message(stdin)
    try:
        payload = json.loads(stripped)
    except json.JSONDecodeError:
        return None, "parse"
    return payload, "ndjson"


def _write_message(stdout: TextIO, payload: Dict[str, Any], framing: str) -> None:
    encoded = json.dumps(payload, separators=(",", ":"))
    if framing == "content-length":
        body = encoded.encode("utf-8")
        stdout.write("Content-Length: {}\r\n\r\n".format(len(body)))
        stdout.flush()
        stdout.buffer.write(body)  # type: ignore[attr-defined]
        stdout.buffer.flush()  # type: ignore[attr-defined]
        return
    stdout.write(encoded + "\n")
    stdout.flush()


def serve(stdin: Optional[TextIO] = None, stdout: Optional[TextIO] = None) -> None:
    runtime = MCPRuntime()
    in_stream = stdin if stdin is not None else sys.stdin
    out_stream = stdout if stdout is not None else sys.stdout
    while True:
        message, framing = _read_message(in_stream)
        if framing == "eof":
            return
        if framing == "parse" or message is None:
            _write_message(out_stream, _jsonrpc_error(None, -32700, "parse error"), "ndjson")
            continue
        response = dispatch(runtime, message)
        if response is not None:
            write_framing = "content-length" if framing == "content-length" else "ndjson"
            _write_message(out_stream, response, write_framing)


def main() -> None:
    serve()


if __name__ == "__main__":
    main()
