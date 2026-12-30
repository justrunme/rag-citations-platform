"""FastAPI surface for health, retrieval, and grounded answers."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, Header, HTTPException

from rag_platform.auth import AuthError, parse_bearer_header
from rag_platform.ingest import default_corpus_dir, load_corpus
from rag_platform.models import AnswerRequest, AnswerResponse, RetrieveRequest, RetrieveResponse
from rag_platform.retriever import Retriever
from rag_platform.service import answer_for_token, authenticate_request_header, retrieve_for_token

STATE: dict[str, object] = {}


def _backend_name() -> str:
    return os.environ.get("RAG_BACKEND", "bm25")


def _require_principal_token(authorization: Optional[str]) -> str:
    try:
        authenticate_request_header(authorization)
        return parse_bearer_header(authorization)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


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
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    load_index()
    yield


app = FastAPI(
    title="RAG citations platform",
    version="0.2.0",
    lifespan=lifespan,
)


@app.get("/healthz")
def healthz() -> dict[str, object]:
    retriever = get_retriever()
    documents = STATE.get("documents") or []
    chunks = STATE.get("chunks") or []
    skipped_missing_acl = STATE.get("skipped_missing_acl") or []
    indexed_documents = len(documents) if isinstance(documents, list) else 0
    indexed_chunks = len(chunks) if isinstance(chunks, list) else 0
    skipped_count = len(skipped_missing_acl) if isinstance(skipped_missing_acl, list) else 0
    return {
        "status": "ok",
        "indexed_documents": indexed_documents,
        "indexed_chunks": indexed_chunks,
        "skipped_missing_acl_count": skipped_count,
        "backend": retriever.backend,
        "auth_mode": "jwt-jwks",
        "fail_closed": True,
    }


@app.post("/v1/retrieve", response_model=RetrieveResponse)
def retrieve(
    request: RetrieveRequest,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
) -> RetrieveResponse:
    retriever = get_retriever()
    token = _require_principal_token(authorization)
    try:
        return retrieve_for_token(retriever, request.query, token, top_k=request.top_k)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@app.post("/v1/answer", response_model=AnswerResponse)
def answer(
    request: AnswerRequest,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
) -> AnswerResponse:
    retriever = get_retriever()
    token = _require_principal_token(authorization)
    try:
        return answer_for_token(
            retriever,
            request.query,
            token,
            top_k=request.top_k,
            min_score=request.min_score,
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


def reset_state_for_tests() -> None:
    STATE.clear()
    load_index()
