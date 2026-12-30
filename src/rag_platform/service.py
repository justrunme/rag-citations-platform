"""Authenticated retrieve and answer entry points shared by HTTP and MCP."""

from __future__ import annotations

from typing import Any, Optional

from rag_platform.answering import build_answer
from rag_platform.auth import (
    AuthError,
    Principal,
    authenticate_authorization_header,
    authenticate_token,
)
from rag_platform.models import AnswerResponse, RetrieveResponse
from rag_platform.retriever import Retriever


def authenticate_request_token(token: Optional[str]) -> Principal:
    return authenticate_token(token)


def authenticate_request_header(authorization: Optional[str]) -> Principal:
    return authenticate_authorization_header(authorization)


def retrieve_for_token(
    retriever: Retriever,
    query: str,
    token: Optional[str],
    top_k: int = 5,
) -> RetrieveResponse:
    principal = authenticate_token(token)
    results = retriever.retrieve(query, top_k=top_k, caller_roles=principal.roles)
    return RetrieveResponse(query=query, backend=retriever.backend, results=results)


def answer_for_token(
    retriever: Retriever,
    query: str,
    token: Optional[str],
    top_k: int = 5,
    min_score: Optional[float] = None,
) -> AnswerResponse:
    principal = authenticate_token(token)
    return build_answer(
        query=query,
        retriever=retriever,
        top_k=top_k,
        min_score=min_score,
        caller_roles=principal.roles,
    )


def denied_payload(error: AuthError) -> dict[str, Any]:
    return {
        "error": error.message,
        "status_code": error.status_code,
        "results": [],
        "citations": [],
        "chunks": [],
    }
