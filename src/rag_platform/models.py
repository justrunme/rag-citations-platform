"""Pydantic models for documents, retrieval, and grounded answers."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class DocumentMeta(BaseModel):
    id: str
    title: str
    source_url: str
    updated_at: str
    owner: str
    access: str = ""
    acl: list[str] = Field(default_factory=list)


class Chunk(BaseModel):
    chunk_id: str
    doc_id: str
    title: str
    section: str
    text: str
    source_url: str
    updated_at: str
    owner: str
    access: str = "public"
    acl: list[str] = Field(default_factory=list)


class Citation(BaseModel):
    marker: str
    doc_id: str
    title: str
    section: str
    source_url: str
    score: float
    excerpt: str


class RetrieveRequest(BaseModel):
    query: str = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=20)


class ScoredChunk(BaseModel):
    chunk_id: str
    doc_id: str
    title: str
    section: str
    text: str
    source_url: str
    updated_at: str
    owner: str
    score: float
    acl: list[str] = Field(default_factory=list)


class RetrieveResponse(BaseModel):
    query: str
    backend: str
    results: list[ScoredChunk]


class AnswerRequest(BaseModel):
    query: str = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=20)
    min_score: Optional[float] = Field(default=None, ge=0.0)


class AnswerResponse(BaseModel):
    query: str
    answer: str
    grounded: bool
    citations: list[Citation]
    abstained: bool
    backend: str
    top_score: float
