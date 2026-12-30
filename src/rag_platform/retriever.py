"""Deterministic BM25 retrieval with optional hybrid dense fusion."""

from __future__ import annotations

import logging
import math
import os
import re
from collections import Counter, defaultdict
from typing import Iterable, Optional, Sequence

from rag_platform.models import Chunk, ScoredChunk
from rag_platform.policy import is_doc_allowed, require_caller, sanitize_chunk_text

LOGGER = logging.getLogger(__name__)

TOKEN_RE = re.compile(r"[a-z0-9]+(?:[-_:][a-z0-9]+)*", re.IGNORECASE)
STOPWORDS = frozenset(
    {
        "a",
        "an",
        "the",
        "and",
        "or",
        "of",
        "to",
        "in",
        "for",
        "on",
        "with",
        "how",
        "what",
        "why",
        "which",
        "who",
        "whom",
        "does",
        "do",
        "did",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "this",
        "that",
        "these",
        "those",
        "from",
        "by",
        "as",
        "at",
        "it",
        "its",
        "into",
        "than",
        "then",
        "vs",
        "versus",
        "about",
        "can",
        "should",
        "would",
        "will",
        "may",
        "must",
        "during",
        "when",
        "where",
        "while",
        "after",
        "before",
        "over",
        "under",
        "between",
        "per",
        "via",
        "using",
        "use",
        "used",
        "keep",
        "keeps",
        "described",
        "explain",
    }
)

DEFAULT_K1 = 1.5
DEFAULT_B = 0.75
DEFAULT_HEADING_BOOST = 1.25
DEFAULT_RRF_K = 60
HYBRID_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"


def tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    for raw in TOKEN_RE.findall(text.lower()):
        parts = [raw]
        if any(sep in raw for sep in ("-", "_", ":")):
            parts.extend(part for part in re.split(r"[-_:]", raw) if part)
        for part in parts:
            if part in STOPWORDS:
                continue
            if len(part) < 2 and not part.isdigit():
                continue
            tokens.append(part)
    return tokens


def _chunk_search_text(chunk: Chunk) -> str:
    # Search the sanitized body so planted injection lines cannot become retrieval bait.
    return " ".join(
        [
            chunk.title,
            chunk.section,
            sanitize_chunk_text(chunk.text),
            chunk.doc_id.replace("-", " "),
        ]
    )


class BM25Index:
    def __init__(
        self,
        chunks: Sequence[Chunk],
        k1: float = DEFAULT_K1,
        b: float = DEFAULT_B,
        heading_boost: float = DEFAULT_HEADING_BOOST,
    ) -> None:
        if not chunks:
            raise ValueError("cannot build a BM25 index over an empty chunk list")
        self.chunks = list(chunks)
        self.k1 = k1
        self.b = b
        self.heading_boost = heading_boost
        self.doc_tokens: list[list[str]] = []
        self.term_freqs: list[Counter[str]] = []
        self.doc_len: list[int] = []
        self.heading_tokens: list[set[str]] = []
        df: dict[str, int] = defaultdict(int)

        for chunk in self.chunks:
            tokens = tokenize(_chunk_search_text(chunk))
            freqs: Counter[str] = Counter(tokens)
            self.doc_tokens.append(tokens)
            self.term_freqs.append(freqs)
            self.doc_len.append(len(tokens) or 1)
            self.heading_tokens.append(set(tokenize(chunk.section + " " + chunk.title)))
            for term in freqs:
                df[term] += 1

        self.n_docs = len(self.chunks)
        self.avgdl = sum(self.doc_len) / float(self.n_docs)
        self.idf: dict[str, float] = {}
        for term, freq in df.items():
            self.idf[term] = math.log(1.0 + (self.n_docs - freq + 0.5) / (freq + 0.5))

    def score_query(self, query: str) -> list[float]:
        query_tokens = tokenize(query)
        scores = [0.0] * self.n_docs
        if not query_tokens:
            return scores
        unique_terms = list(dict.fromkeys(query_tokens))
        for idx in range(self.n_docs):
            score = 0.0
            freqs = self.term_freqs[idx]
            dl = self.doc_len[idx]
            for term in unique_terms:
                tf = freqs.get(term, 0)
                if tf <= 0:
                    continue
                idf = self.idf.get(term, 0.0)
                denom = tf + self.k1 * (1.0 - self.b + self.b * dl / self.avgdl)
                score += idf * (tf * (self.k1 + 1.0)) / denom
            if score > 0.0 and any(term in self.heading_tokens[idx] for term in unique_terms):
                score *= self.heading_boost
            scores[idx] = score
        return scores

    def ranked_indices(
        self,
        query: str,
        allowed_indices: Optional[Sequence[int]] = None,
    ) -> list[tuple[int, float]]:
        scores = self.score_query(query)
        candidate = range(self.n_docs) if allowed_indices is None else allowed_indices
        ranked = [(idx, scores[idx]) for idx in candidate if scores[idx] > 0.0]
        ranked.sort(key=lambda item: (-item[1], self.chunks[item[0]].chunk_id))
        return ranked


def dense_backend_available() -> bool:
    try:
        import numpy  # noqa: F401
        from sentence_transformers import SentenceTransformer  # noqa: F401
    except ImportError:
        return False
    return True


def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[int]],
    k: int = DEFAULT_RRF_K,
) -> dict[int, float]:
    fused: dict[int, float] = defaultdict(float)
    for ranking in rankings:
        for rank, idx in enumerate(ranking, start=1):
            fused[idx] += 1.0 / (k + rank)
    return dict(fused)


class HybridIndex:
    def __init__(self, chunks: Sequence[Chunk], bm25: BM25Index) -> None:
        try:
            import numpy as np
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise RuntimeError(
                "hybrid backend requires sentence-transformers and numpy; "
                'install with pip install -e ".[dense]"'
            ) from exc
        self.np = np
        self.chunks = list(chunks)
        self.bm25 = bm25
        model_name = os.environ.get("RAG_DENSE_MODEL", HYBRID_MODEL_NAME)
        self.model = SentenceTransformer(model_name)
        corpus_texts = [_chunk_search_text(chunk) for chunk in self.chunks]
        embeddings = self.model.encode(corpus_texts, normalize_embeddings=True)
        self.embeddings = np.asarray(embeddings, dtype="float32")

    def dense_scores(self, query: str) -> list[float]:
        vector = self.model.encode([query], normalize_embeddings=True)
        query_vec = self.np.asarray(vector[0], dtype="float32")
        scores = self.embeddings.dot(query_vec)
        return [float(value) for value in scores]

    def ranked_indices(
        self,
        query: str,
        top_k: int,
        allowed_indices: Optional[Sequence[int]] = None,
    ) -> list[tuple[int, float]]:
        if allowed_indices is None:
            allowed = list(range(len(self.chunks)))
        else:
            allowed = list(allowed_indices)
        allowed_set = set(allowed)
        bm25_ranked = [
            idx for idx, _score in self.bm25.ranked_indices(query, allowed_indices=allowed)
        ]
        dense = self.dense_scores(query)
        dense_ranked = sorted(
            allowed,
            key=lambda idx: (-dense[idx], self.chunks[idx].chunk_id),
        )
        dense_ranked = [idx for idx in dense_ranked if dense[idx] > 0.0]
        fused = reciprocal_rank_fusion([bm25_ranked, dense_ranked])
        bm25_scores = self.bm25.score_query(query)
        ranked: list[tuple[int, float]] = []
        for idx, rrf_score in fused.items():
            if idx not in allowed_set:
                continue
            blended = (rrf_score * 10.0) + bm25_scores[idx]
            ranked.append((idx, blended))
        ranked.sort(key=lambda item: (-item[1], self.chunks[item[0]].chunk_id))
        return ranked[: max(top_k * 4, top_k)]


class Retriever:
    def __init__(self, chunks: Sequence[Chunk], backend: str = "bm25") -> None:
        requested = (backend or "bm25").strip().lower()
        self.chunks = list(chunks)
        self.bm25 = BM25Index(self.chunks)
        self.hybrid: Optional[HybridIndex] = None
        self.backend = "bm25"

        if requested == "hybrid":
            self.hybrid = HybridIndex(self.chunks, self.bm25)
            self.backend = "hybrid"
        elif requested != "bm25":
            raise ValueError("unknown retrieval backend: {}".format(requested))

    def allowed_indices(self, caller_roles: Sequence[str]) -> list[int]:
        return [
            idx
            for idx, chunk in enumerate(self.chunks)
            if is_doc_allowed(chunk.acl, caller_roles)
        ]

    def retrieve(
        self,
        query: str,
        top_k: int = 5,
        caller_roles: Optional[Sequence[str]] = None,
    ) -> list[ScoredChunk]:
        if top_k < 1:
            raise ValueError("top_k must be >= 1")
        normalized_roles = require_caller(caller_roles)
        allowed = self.allowed_indices(normalized_roles)
        if self.backend == "hybrid" and self.hybrid is not None:
            ranked = self.hybrid.ranked_indices(query, top_k=top_k, allowed_indices=allowed)
        else:
            ranked = self.bm25.ranked_indices(query, allowed_indices=allowed)
        results: list[ScoredChunk] = []
        for idx, score in ranked[:top_k]:
            chunk = self.chunks[idx]
            # Defense in depth: re-check ACL after ranking, before returning a chunk.
            if not is_doc_allowed(chunk.acl, normalized_roles):
                continue
            results.append(
                ScoredChunk(
                    chunk_id=chunk.chunk_id,
                    doc_id=chunk.doc_id,
                    title=chunk.title,
                    section=chunk.section,
                    text=sanitize_chunk_text(chunk.text),
                    source_url=chunk.source_url,
                    updated_at=chunk.updated_at,
                    owner=chunk.owner,
                    score=round(float(score), 6),
                    acl=list(chunk.acl),
                )
            )
        return results


def unique_doc_ids(results: Iterable[ScoredChunk]) -> list[str]:
    seen: list[str] = []
    for item in results:
        if item.doc_id not in seen:
            seen.append(item.doc_id)
    return seen
