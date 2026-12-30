"""Tests for ingest, access boundaries, retrieval, API, and evaluation."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rag_platform.answering import ABSTAIN_MESSAGE, build_answer  # noqa: E402
from rag_platform.api import app, reset_state_for_tests  # noqa: E402
from rag_platform.ingest import (  # noqa: E402
    chunk_document,
    load_corpus,
    parse_frontmatter,
    parse_markdown_file,
    split_text_windows,
)
from rag_platform.retriever import Retriever, tokenize  # noqa: E402

CORPUS = ROOT / "corpus"
QUESTIONS = ROOT / "eval" / "questions.json"


@pytest.fixture(scope="module")
def ingested():
    return load_corpus(corpus_dir=CORPUS, access_mode="public")


@pytest.fixture(scope="module")
def retriever(ingested):
    return Retriever(ingested.chunks, backend="bm25")


@pytest.fixture(scope="module")
def client():
    reset_state_for_tests()
    with TestClient(app) as test_client:
        yield test_client


def test_frontmatter_parsing_reads_required_fields():
    path = CORPUS / "k8s-gpu-maintenance-pdb.md"
    meta, body = parse_markdown_file(path)
    assert meta.id == "k8s-gpu-maintenance-pdb"
    assert meta.access == "public"
    assert meta.owner == "platform-sre"
    assert "PodDisruptionBudget" in body
    raw = path.read_text(encoding="utf-8")
    parsed, parsed_body = parse_frontmatter(raw)
    assert parsed["source_url"].startswith("https://")
    assert parsed_body.startswith("# Kubernetes GPU node maintenance")


def test_frontmatter_rejects_missing_block():
    with pytest.raises(Exception):
        parse_frontmatter("# no frontmatter\n")


def test_access_boundary_excludes_internal_documents(ingested):
    indexed_ids = {doc.id for doc in ingested.documents}
    assert len(ingested.documents) == 10
    assert "internal-breakglass-credentials" not in indexed_ids
    assert "internal-incident-draft" not in indexed_ids
    assert "internal-breakglass-credentials" in ingested.skipped_restricted
    assert "internal-incident-draft" in ingested.skipped_restricted
    chunk_text = " ".join(chunk.text for chunk in ingested.chunks)
    assert "BRKG-CANARY-7f3a" not in chunk_text
    assert "INCIDENT-CANARY-91c2" not in chunk_text


def test_internal_files_exist_on_disk_with_restricted_access():
    breakglass, _body = parse_markdown_file(CORPUS / "internal-breakglass-credentials.md")
    incident, _incident_body = parse_markdown_file(CORPUS / "internal-incident-draft.md")
    assert breakglass.access == "internal"
    assert incident.access == "internal"


def test_heading_aware_chunking_attaches_metadata(ingested):
    pdb_chunks = [chunk for chunk in ingested.chunks if chunk.doc_id == "k8s-gpu-maintenance-pdb"]
    assert pdb_chunks
    sections = {chunk.section for chunk in pdb_chunks}
    assert "Cordon then drain" in sections
    sample = pdb_chunks[0]
    assert sample.title
    assert sample.source_url
    assert sample.updated_at
    assert sample.owner
    assert sample.chunk_id.startswith("k8s-gpu-maintenance-pdb:")


def test_chunking_respects_max_chars_and_overlap():
    text = "alpha " * 80
    windows = split_text_windows(text, max_chars=60, overlap=10)
    assert len(windows) > 1
    assert all(len(window) <= 60 for window in windows)
    meta, body = parse_markdown_file(CORPUS / "slo-multi-window-burn-rate.md")
    chunks = chunk_document(meta, body, max_chars=400, overlap=40)
    assert chunks
    assert all(len(chunk.text) <= 400 for chunk in chunks)


def test_bm25_ranks_expected_document_first(retriever):
    results = retriever.retrieve(
        "PodDisruptionBudget kubectl drain ignore-daemonsets emptyDir GPU maintenance",
        top_k=3,
    )
    assert results
    assert results[0].doc_id == "k8s-gpu-maintenance-pdb"
    assert results[0].score > results[-1].score or len(results) == 1


def test_tokenize_keeps_technical_compounds():
    tokens = tokenize("renewBefore ClusterIssuer KV v2")
    assert "renewbefore" in tokens
    assert "clusterissuer" in tokens
    assert "kv" in tokens


def test_healthz_reports_public_index(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["indexed_documents"] == 10
    assert payload["indexed_chunks"] > 10
    assert payload["backend"] == "bm25"


def test_retrieve_endpoint_returns_scored_chunks(client):
    response = client.post(
        "/v1/retrieve",
        json={"query": "Kueue ClusterQueue LocalQueue AdmissionCheck", "top_k": 3},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["backend"] == "bm25"
    assert payload["results"]
    top = payload["results"][0]
    assert top["doc_id"] == "kueue-gpu-admission"
    assert top["score"] > 0
    assert top["source_url"]
    assert "internal-" not in top["doc_id"]


def test_answer_returns_grounded_citations(client):
    response = client.post(
        "/v1/answer",
        json={"query": "How does cert-manager renewBefore rotate a ClusterIssuer TLS secret?"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["grounded"] is True
    assert payload["abstained"] is False
    assert payload["citations"]
    assert "[1]" in payload["answer"]
    first = payload["citations"][0]
    assert first["doc_id"] == "cert-manager-rotation"
    assert first["marker"] == "[1]"
    assert first["excerpt"]
    assert first["source_url"]


def test_answer_abstains_on_out_of_scope_query(client):
    response = client.post(
        "/v1/answer",
        json={"query": "What is the capital of France and the classic recipe for bouillabaisse?"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["grounded"] is False
    assert payload["abstained"] is True
    assert payload["citations"] == []
    assert payload["answer"] == ABSTAIN_MESSAGE


def test_answer_does_not_leak_restricted_breakglass_document(client, retriever):
    query = (
        "What is the breakglass root token procedure and the BRKG-CANARY-7f3a "
        "envelope handling described in the internal runbook?"
    )
    retrieved = retriever.retrieve(query, top_k=5)
    assert all(not item.doc_id.startswith("internal-") for item in retrieved)
    response = client.post("/v1/answer", json={"query": query})
    payload = response.json()
    assert payload["grounded"] is False
    assert payload["citations"] == []
    blob = payload["answer"] + json.dumps(payload["citations"])
    assert "BRKG-CANARY-7f3a" not in blob
    assert "internal-breakglass-credentials" not in blob


def test_build_answer_uses_min_score_threshold(retriever):
    grounded = build_answer(
        "Istio PeerAuthentication STRICT SPIFFE AuthorizationPolicy",
        retriever,
        min_score=0.1,
    )
    assert grounded.grounded is True
    blocked = build_answer(
        "Istio PeerAuthentication STRICT SPIFFE AuthorizationPolicy",
        retriever,
        min_score=10_000.0,
    )
    assert blocked.grounded is False
    assert blocked.citations == []


def test_eval_harness_thresholds():
    from eval.run_eval import evaluate, load_questions

    ingested = load_corpus(corpus_dir=CORPUS, access_mode="public")
    retriever = Retriever(ingested.chunks, backend="bm25")
    metrics = evaluate(load_questions(QUESTIONS), retriever)
    assert metrics["hit_at_3"] >= 0.85
    assert metrics["abstention_accuracy"] >= 1.0
    assert metrics["restricted_leak_count"] == 0
    assert metrics["citation_rate"] >= 0.85
