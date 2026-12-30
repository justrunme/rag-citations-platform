"""Official MCP SDK server exposing retrieve and answer tools over stdio."""

from __future__ import annotations

import os
from typing import Any, Optional

from mcp.server.fastmcp import FastMCP

from rag_platform.auth import AuthError
from rag_platform.ingest import default_corpus_dir, load_corpus
from rag_platform.retriever import Retriever
from rag_platform.service import answer_for_token, denied_payload, retrieve_for_token

SERVER_NAME = "rag-citations-platform"
SERVER_VERSION = "0.2.0"

mcp = FastMCP(SERVER_NAME)

_RETRIEVER: Optional[Retriever] = None


def _backend_name() -> str:
    return os.environ.get("RAG_BACKEND", "bm25")


def get_retriever() -> Retriever:
    global _RETRIEVER
    if _RETRIEVER is None:
        ingested = load_corpus(corpus_dir=default_corpus_dir())
        if not ingested.chunks:
            raise RuntimeError("ACL-tagged corpus index is empty")
        _RETRIEVER = Retriever(ingested.chunks, backend=_backend_name())
    return _RETRIEVER


def reset_retriever_for_tests() -> None:
    global _RETRIEVER
    _RETRIEVER = None


def _clamp_top_k(top_k: int) -> int:
    if top_k < 1:
        return 1
    if top_k > 20:
        return 20
    return top_k


@mcp.tool()
def retrieve_docs(query: str, bearer_token: str, top_k: int = 3) -> dict[str, Any]:
    """Retrieve ranked corpus chunks visible to the verified JWT roles."""
    try:
        response = retrieve_for_token(
            get_retriever(),
            query.strip(),
            bearer_token,
            top_k=_clamp_top_k(int(top_k)),
        )
    except AuthError as exc:
        payload = denied_payload(exc)
        payload["is_error"] = True
        return payload
    return {
        "query": response.query,
        "backend": response.backend,
        "results": [item.model_dump() for item in response.results],
        "chunks": [item.model_dump() for item in response.results],
        "is_error": False,
    }


@mcp.tool()
def answer_with_citations(query: str, bearer_token: str, top_k: int = 3) -> dict[str, Any]:
    """Return an extractive answer with citations for the verified JWT roles."""
    try:
        answer = answer_for_token(
            get_retriever(),
            query.strip(),
            bearer_token,
            top_k=_clamp_top_k(int(top_k)),
        )
    except AuthError as exc:
        payload = denied_payload(exc)
        payload["answer"] = ""
        payload["grounded"] = False
        payload["abstained"] = True
        payload["is_error"] = True
        return payload
    dumped = answer.model_dump()
    dumped["results"] = []
    dumped["chunks"] = []
    dumped["is_error"] = False
    return dumped


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
