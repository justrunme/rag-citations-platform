"""FastAPI surface for health, retrieval, and grounded answers."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import Dict, Optional

from fastapi import FastAPI, HTTPException

from rag_platform.answering import build_answer
from rag_platform.ingest import default_corpus_dir, load_corpus
from rag_platform.models import AnswerRequest, AnswerResponse, RetrieveRequest, RetrieveResponse
from rag_platform.retriever import Retriever

STATE: Dict[str, object] = {}


def _backend_name() -> str:
    return os.environ.get("RAG_BACKEND", "bm25")


def load_index() -> None:
    corpus_dir = default_corpus_dir()
    ingested = load_corpus(corpus_dir=corpus_dir, access_mode="public")
    if not ingested.chunks:
        raise RuntimeError("public corpus index is empty: {}".format(corpus_dir))
    retriever = Retriever(ingested.chunks, backend=_backend_name())
    STATE["corpus_dir"] = str(corpus_dir)
    STATE["documents"] = ingested.documents
    STATE["chunks"] = ingested.chunks
    STATE["skipped_restricted"] = ingested.skipped_restricted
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
    return {
        "status": "ok",
        "indexed_documents": len(documents),
        "indexed_chunks": len(chunks),
        "backend": retriever.backend,
    }


@app.post("/v1/retrieve", response_model=RetrieveResponse)
def retrieve(request: RetrieveRequest) -> RetrieveResponse:
    retriever = get_retriever()
    results = retriever.retrieve(request.query, top_k=request.top_k)
    return RetrieveResponse(query=request.query, backend=retriever.backend, results=results)


@app.post("/v1/answer", response_model=AnswerResponse)
def answer(request: AnswerRequest) -> AnswerResponse:
    retriever = get_retriever()
    return build_answer(
        query=request.query,
        retriever=retriever,
        top_k=request.top_k,
        min_score=request.min_score,
    )


def reset_state_for_tests() -> None:
    STATE.clear()
    load_index()
