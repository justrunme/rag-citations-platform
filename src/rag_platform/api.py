"""FastAPI surface for health, retrieval, and grounded answers."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import Dict, List, Optional, Sequence

from fastapi import FastAPI, Header, HTTPException

from rag_platform.answering import build_answer
from rag_platform.ingest import default_corpus_dir, load_corpus
from rag_platform.models import AnswerRequest, AnswerResponse, RetrieveRequest, RetrieveResponse
from rag_platform.policy import AccessDeniedError, validate_caller
from rag_platform.retriever import Retriever

STATE: Dict[str, object] = {}

ACCESS_DENIED_DETAIL = "Access denied: missing or unknown caller role"


def _backend_name() -> str:
    return os.environ.get("RAG_BACKEND", "bm25")


def parse_roles_header(header_value: Optional[str]) -> Optional[List[str]]:
    if header_value is None:
        return None
    parts = [part.strip() for part in header_value.split(",")]
    roles = [part for part in parts if part]
    if not roles and header_value.strip() == "":
        return []
    return roles


def resolve_caller_roles(
    body_roles: Optional[Sequence[str]],
    header_value: Optional[str],
) -> Optional[List[str]]:
    if body_roles is not None:
        return list(body_roles)
    return parse_roles_header(header_value)


def enforce_caller(caller_roles: Optional[Sequence[str]]) -> List[str]:
    decision = validate_caller(caller_roles)
    if not decision.allowed:
        raise HTTPException(status_code=403, detail=ACCESS_DENIED_DETAIL)
    return list(decision.normalized_roles)


def load_index() -> None:
    corpus_dir = default_corpus_dir()
    ingested = load_corpus(corpus_dir=corpus_dir)
    if not ingested.chunks:
        raise RuntimeError("ACL-tagged corpus index is empty: {}".format(corpus_dir))
    retriever = Retriever(ingested.chunks, backend=_backend_name())
    STATE["corpus_dir"] = str(corpus_dir)
    STATE["documents"] = ingested.documents
    STATE["chunks"] = ingested.chunks
    STATE["skipped_restricted"] = ingested.skipped_restricted
    STATE["skipped_missing_acl"] = ingested.skipped_missing_acl
    STATE["retriever"] = retriever


def get_retriever() -> Retriever:
    retriever = STATE.get("retriever")
    if retriever is None:
        load_index()
        retriever = STATE.get("retriever")
    if not isinstance(retriever, Retriever):
        raise HTTPException(status_code=503, detail="index is not loaded")
    return retriever


@asynccontextmanager
async def lifespan(_app: FastAPI):
    load_index()
    yield


app = FastAPI(
    title="RAG citations platform",
    version="0.1.0",
    lifespan=lifespan,
)


@app.get("/healthz")
def healthz() -> Dict[str, object]:
    retriever = get_retriever()
    documents = STATE.get("documents") or []
    chunks = STATE.get("chunks") or []
    skipped_missing_acl = STATE.get("skipped_missing_acl") or []
    return {
        "status": "ok",
        "indexed_documents": len(documents),
        "indexed_chunks": len(chunks),
        "skipped_missing_acl_count": len(skipped_missing_acl),
        "backend": retriever.backend,
        "fail_closed": True,
    }


@app.post("/v1/retrieve", response_model=RetrieveResponse)
def retrieve(
    request: RetrieveRequest,
    x_caller_roles: Optional[str] = Header(default=None, alias="X-Caller-Roles"),
) -> RetrieveResponse:
    retriever = get_retriever()
    caller_roles = enforce_caller(resolve_caller_roles(request.caller_roles, x_caller_roles))
    try:
        results = retriever.retrieve(
            request.query,
            top_k=request.top_k,
            caller_roles=caller_roles,
        )
    except AccessDeniedError:
        raise HTTPException(status_code=403, detail=ACCESS_DENIED_DETAIL)
    return RetrieveResponse(query=request.query, backend=retriever.backend, results=results)


@app.post("/v1/answer", response_model=AnswerResponse)
def answer(
    request: AnswerRequest,
    x_caller_roles: Optional[str] = Header(default=None, alias="X-Caller-Roles"),
) -> AnswerResponse:
    retriever = get_retriever()
    caller_roles = enforce_caller(resolve_caller_roles(request.caller_roles, x_caller_roles))
    try:
        return build_answer(
            query=request.query,
            retriever=retriever,
            top_k=request.top_k,
            min_score=request.min_score,
            caller_roles=caller_roles,
        )
    except AccessDeniedError:
        raise HTTPException(status_code=403, detail=ACCESS_DENIED_DETAIL)


def reset_state_for_tests() -> None:
    STATE.clear()
    load_index()
