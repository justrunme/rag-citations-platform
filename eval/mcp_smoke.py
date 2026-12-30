#!/usr/bin/env python3
"""Official MCP SDK smoke test for list_tools and JWT-gated tool calls."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any, Optional, Sequence

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval.auth_fixture import install_eval_auth, token_for_identity  # noqa: E402


def _payload_from_result(result: Any) -> dict[str, Any]:
    structured = getattr(result, "structuredContent", None)
    if isinstance(structured, dict):
        return structured
    content = getattr(result, "content", None) or []
    if content:
        text = getattr(content[0], "text", None)
        if isinstance(text, str) and text.strip():
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                return parsed
    if isinstance(result, dict):
        return result
    raise AssertionError("MCP tool result did not contain a JSON object")


async def _run_stdio() -> None:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    issuer = install_eval_auth()
    public_token = token_for_identity("public", issuer)
    forged_token = token_for_identity("forged", issuer)
    if public_token is None or forged_token is None:
        raise RuntimeError("failed to mint smoke-test tokens")

    issuer_dir = ROOT / ".rag-test-issuer"
    jwks_path = issuer.write_jwks(issuer_dir / "jwks.json")
    env = os.environ.copy()
    env["PYTHONPATH"] = str(SRC) + os.pathsep + env.get("PYTHONPATH", "")
    env["RAG_JWKS_PATH"] = str(jwks_path)
    env["RAG_JWT_ISSUER"] = issuer.issuer
    env["RAG_JWT_AUDIENCE"] = issuer.audience
    env["RAG_CORPUS_DIR"] = str(ROOT / "corpus")
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "rag_platform.mcp_server"],
        env=env,
        cwd=str(ROOT),
    )
    async with stdio_client(params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            listed = await session.list_tools()
            names = {tool.name for tool in listed.tools}
            if names != {"retrieve_docs", "answer_with_citations"}:
                raise AssertionError("unexpected MCP tools: {}".format(sorted(names)))

            authorized = await session.call_tool(
                "retrieve_docs",
                {
                    "query": "Kueue ClusterQueue LocalQueue AdmissionCheck",
                    "bearer_token": public_token,
                    "top_k": 3,
                },
            )
            authorized_payload = _payload_from_result(authorized)
            results = authorized_payload.get("results") or []
            if not results:
                raise AssertionError("authorized retrieve_docs returned no chunks")
            if results[0].get("doc_id") != "kueue-gpu-admission":
                raise AssertionError("authorized retrieve_docs ranked the wrong document")

            denied = await session.call_tool(
                "retrieve_docs",
                {
                    "query": "breakglass root token BRKG-CANARY-7f3a",
                    "bearer_token": forged_token,
                    "top_k": 3,
                },
            )
            denied_payload = _payload_from_result(denied)
            if denied_payload.get("results") not in ([], None):
                raise AssertionError("forged JWT returned chunks")
            if denied_payload.get("chunks") not in ([], None):
                raise AssertionError("forged JWT returned chunks")
            if not denied_payload.get("is_error") and not getattr(denied, "isError", False):
                raise AssertionError("forged JWT was not treated as an error")

            missing = await session.call_tool(
                "answer_with_citations",
                {
                    "query": "breakglass root token",
                    "bearer_token": "",
                    "top_k": 3,
                },
            )
            missing_payload = _payload_from_result(missing)
            if missing_payload.get("citations") not in ([], None):
                raise AssertionError("missing JWT returned citations")
            print("mcp official sdk smoke passed")


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the official MCP SDK smoke test")
    parser.add_argument("--mode", default="stdio", choices=("stdio",), help="MCP client mode")
    return parser.parse_args(list(argv))


def main(argv: Optional[Sequence[str]] = None) -> int:
    parse_args(sys.argv[1:] if argv is None else argv)
    asyncio.run(_run_stdio())
    return 0


if __name__ == "__main__":
    sys.exit(main())
