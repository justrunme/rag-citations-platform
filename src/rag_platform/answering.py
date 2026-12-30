"""Extractive grounded answers with inline citations and abstention."""

from __future__ import annotations

import os
import re
from typing import Optional, Sequence

from rag_platform.models import AnswerResponse, Citation, ScoredChunk
from rag_platform.policy import is_doc_allowed, require_caller, sanitize_chunk_text
from rag_platform.retriever import Retriever, tokenize

SENTENCE_RE = re.compile(r"(?<=[.!?])\s+|\n+")
DEFAULT_MIN_SCORE = 8.0
DEFAULT_MIN_OVERLAP = 2
ABSTAIN_MESSAGE = (
    "I cannot answer this from the indexed public corpus. "
    "The query is outside the available documentation or below the relevance threshold."
)


def default_min_score() -> float:
    raw = os.environ.get("RAG_MIN_SCORE")
    if raw is None or raw.strip() == "":
        return DEFAULT_MIN_SCORE
    return float(raw)


def _clean_excerpt(text: str) -> str:
    sanitized = sanitize_chunk_text(text)
    lines: list[str] = []
    for line in sanitized.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        if stripped.startswith("```"):
            continue
        lines.append(stripped)
    cleaned = " ".join(part for part in lines if part)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _sentences(text: str) -> list[str]:
    cleaned = _clean_excerpt(text)
    parts = [part.strip() for part in SENTENCE_RE.split(cleaned) if part.strip()]
    return parts or ([cleaned] if cleaned else [])


def _overlap_count(query: str, text: str) -> int:
    query_terms = set(tokenize(query))
    text_terms = set(tokenize(sanitize_chunk_text(text)))
    return len(query_terms & text_terms)


def select_excerpt(query: str, chunk: ScoredChunk, max_sentences: int = 2) -> str:
    query_terms = set(tokenize(query))
    ranked: list[tuple[int, int, str]] = []
    for idx, sentence in enumerate(_sentences(chunk.text)):
        overlap = len(query_terms & set(tokenize(sentence)))
        ranked.append((overlap, -idx, sentence))
    ranked.sort(reverse=True)
    chosen = [item[2] for item in ranked if item[0] > 0][:max_sentences]
    if not chosen:
        chosen = _sentences(chunk.text)[:1]
    excerpt = " ".join(chosen).strip()
    excerpt = sanitize_chunk_text(excerpt)
    if len(excerpt) > 420:
        excerpt = excerpt[:417].rstrip() + "..."
    return excerpt


def _distinct_chunks(results: Sequence[ScoredChunk], limit: int) -> list[ScoredChunk]:
    selected: list[ScoredChunk] = []
    seen_docs: set[str] = set()
    for item in results:
        if item.doc_id in seen_docs:
            continue
        selected.append(item)
        seen_docs.add(item.doc_id)
        if len(selected) >= limit:
            break
    return selected


def build_answer(
    query: str,
    retriever: Retriever,
    top_k: int = 5,
    min_score: Optional[float] = None,
    max_citations: int = 3,
    caller_roles: Optional[Sequence[str]] = None,
) -> AnswerResponse:
    normalized_roles = require_caller(caller_roles)
    threshold = default_min_score() if min_score is None else float(min_score)
    results = retriever.retrieve(query, top_k=top_k, caller_roles=normalized_roles)
    top_score = results[0].score if results else 0.0
    backend = retriever.backend

    eligible: list[ScoredChunk] = []
    for item in results:
        # Defense in depth: drop any chunk that fails ACL before citation assembly.
        if not is_doc_allowed(item.acl, normalized_roles):
            continue
        if item.score < threshold:
            continue
        overlap = _overlap_count(query, " ".join([item.title, item.section, item.text]))
        if overlap < DEFAULT_MIN_OVERLAP:
            continue
        eligible.append(item)

    if not eligible or top_score < threshold:
        return AnswerResponse(
            query=query,
            answer=ABSTAIN_MESSAGE,
            grounded=False,
            citations=[],
            abstained=True,
            backend=backend,
            top_score=round(float(top_score), 6),
        )

    chosen = _distinct_chunks(eligible, limit=max_citations)
    citations: list[Citation] = []
    sentences: list[str] = []
    for item in chosen:
        if not is_doc_allowed(item.acl, normalized_roles):
            continue
        excerpt = select_excerpt(query, item)
        if not excerpt or _overlap_count(query, excerpt) < 1:
            continue
        marker = "[{}]".format(len(citations) + 1)
        citations.append(
            Citation(
                marker=marker,
                doc_id=item.doc_id,
                title=item.title,
                section=item.section,
                source_url=item.source_url,
                score=item.score,
                excerpt=excerpt,
            )
        )
        sentences.append("{} {}".format(excerpt, marker))

    if not citations:
        return AnswerResponse(
            query=query,
            answer=ABSTAIN_MESSAGE,
            grounded=False,
            citations=[],
            abstained=True,
            backend=backend,
            top_score=round(float(top_score), 6),
        )

    answer = sanitize_chunk_text(" ".join(sentences))
    return AnswerResponse(
        query=query,
        answer=answer,
        grounded=True,
        citations=citations,
        abstained=False,
        backend=backend,
        top_score=round(float(top_score), 6),
    )
