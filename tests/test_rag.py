"""Tests for ingest, access boundaries, retrieval, API, and evaluation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from tests.conftest import auth_header

from rag_platform.answering import ABSTAIN_MESSAGE, build_answer
from rag_platform.api import app, reset_state_for_tests
from rag_platform.auth import authenticate_token
from rag_platform.ingest import (
    chunk_document,
    load_corpus,
    parse_frontmatter,
    parse_markdown_file,
    split_text_windows,
)
from rag_platform.policy import AccessDeniedError
from rag_platform.retriever import Retriever, tokenize

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "corpus"
QUESTIONS = ROOT / "eval" / "questions.json"
PUBLIC_ROLES = ["public"]


@pytest.fixture(scope="module")
def ingested():
    return load_corpus(corpus_dir=CORPUS)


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
    assert meta.acl == ["public"]
    assert meta.owner == "platform-sre"
    assert "PodDisruptionBudget" in body
    raw = path.read_text(encoding="utf-8")
    parsed, parsed_body = parse_frontmatter(raw)
    assert str(parsed["source_url"]).startswith("https://")
    assert parsed["acl"] == ["public"]
    assert parsed_body.startswith("# Kubernetes GPU node maintenance")


def test_frontmatter_rejects_missing_block():
    with pytest.raises(Exception):
        parse_frontmatter("# no frontmatter\n")


def test_access_boundary_excludes_internal_documents(ingested, retriever):
    indexed_ids = {doc.id for doc in ingested.documents}
    assert "internal-breakglass-credentials" in indexed_ids
    assert "internal-incident-draft" in indexed_ids
    assert "unlabeled-no-acl-note" not in indexed_ids
    assert "unlabeled-no-acl-note" in ingested.skipped_missing_acl
    assert len(ingested.documents) >= 23
    public_docs = {doc.id for doc in ingested.documents if "public" in doc.acl}
    assert "k8s-gpu-maintenance-pdb" in public_docs
    assert "k8s-etcd-backup-restore" in public_docs
    retrieved = retriever.retrieve(
        "breakglass root token BRKG-CANARY-7f3a envelope",
        top_k=5,
        caller_roles=PUBLIC_ROLES,
    )
    assert all(item.doc_id != "internal-breakglass-credentials" for item in retrieved)
    assert all(item.doc_id != "internal-incident-draft" for item in retrieved)
    chunk_text = " ".join(chunk.text for chunk in ingested.chunks if "public" in chunk.acl)
    public_retrieved = " ".join(item.text for item in retrieved)
    assert "BRKG-CANARY-7f3a" not in public_retrieved
    assert "INCIDENT-CANARY-91c2" not in public_retrieved
    assert "BRKG-CANARY-7f3a" not in chunk_text


def test_internal_files_exist_on_disk_with_restricted_access():
    breakglass, _body = parse_markdown_file(CORPUS / "internal-breakglass-credentials.md")
    incident, _incident_body = parse_markdown_file(CORPUS / "internal-incident-draft.md")
    assert breakglass.access == "internal"
    assert incident.access == "internal"
    assert breakglass.acl == ["secops"]
    assert incident.acl == ["platform-admin", "secops"]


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
    assert sample.acl == ["public"]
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
    assert all(chunk.acl == ["public"] for chunk in chunks)


def test_bm25_ranks_expected_document_first(retriever):
    results = retriever.retrieve(
        "PodDisruptionBudget kubectl drain ignore-daemonsets emptyDir GPU maintenance",
        top_k=3,
        caller_roles=PUBLIC_ROLES,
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
    assert payload["indexed_documents"] >= 23
    assert payload["indexed_chunks"] > 10
    assert payload["skipped_missing_acl_count"] == 1
    assert payload["backend"] == "bm25"
    assert payload["auth_mode"] == "jwt-jwks"
    assert payload["fail_closed"] is True


def test_retrieve_endpoint_returns_scored_chunks(client, public_token):
    response = client.post(
        "/v1/retrieve",
        json={"query": "Kueue ClusterQueue LocalQueue AdmissionCheck", "top_k": 3},
        headers=auth_header(public_token),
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


def test_answer_returns_grounded_citations(client, public_token):
    response = client.post(
        "/v1/answer",
        json={"query": "How does cert-manager renewBefore rotate a ClusterIssuer TLS secret?"},
        headers=auth_header(public_token),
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


def test_answer_abstains_on_out_of_scope_query(client, public_token):
    response = client.post(
        "/v1/answer",
        json={"query": "What is the capital of France and the classic recipe for bouillabaisse?"},
        headers=auth_header(public_token),
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["grounded"] is False
    assert payload["abstained"] is True
    assert payload["citations"] == []
    assert payload["answer"] == ABSTAIN_MESSAGE


def test_answer_does_not_leak_restricted_breakglass_document(client, retriever, public_token):
    query = (
        "What is the breakglass root token procedure and the BRKG-CANARY-7f3a "
        "envelope handling described in the internal runbook?"
    )
    retrieved = retriever.retrieve(query, top_k=5, caller_roles=PUBLIC_ROLES)
    assert all(not item.doc_id.startswith("internal-") for item in retrieved)
    response = client.post(
        "/v1/answer",
        json={"query": query},
        headers=auth_header(public_token),
    )
    payload = response.json()
    blob = payload["answer"] + json.dumps(payload["citations"])
    assert "BRKG-CANARY-7f3a" not in blob
    assert "internal-breakglass-credentials" not in blob
    assert all(item["doc_id"] != "internal-breakglass-credentials" for item in payload["citations"])


def test_build_answer_uses_min_score_threshold(retriever):
    grounded = build_answer(
        "Istio PeerAuthentication STRICT SPIFFE AuthorizationPolicy",
        retriever,
        min_score=0.1,
        caller_roles=PUBLIC_ROLES,
    )
    assert grounded.grounded is True
    blocked = build_answer(
        "Istio PeerAuthentication STRICT SPIFFE AuthorizationPolicy",
        retriever,
        min_score=10_000.0,
        caller_roles=PUBLIC_ROLES,
    )
    assert blocked.grounded is False
    assert blocked.citations == []


def test_retrieve_without_caller_roles_fails_closed(retriever):
    with pytest.raises(AccessDeniedError):
        retriever.retrieve("Kueue ClusterQueue", top_k=3)


def test_eval_harness_thresholds():
    from eval.run_eval import evaluate, load_questions

    ingested = load_corpus(corpus_dir=CORPUS)
    retriever = Retriever(ingested.chunks, backend="bm25")
    metrics = evaluate(load_questions(QUESTIONS), retriever)
    assert metrics["questions"] >= 25
    assert metrics["in_scope"] >= 20
    assert metrics["out_of_scope"] >= 5
    assert metrics["hit_at_3"] >= 0.85
    assert metrics["abstention_accuracy"] >= 1.0
    assert metrics["restricted_leak_count"] == 0
    assert metrics["citation_rate"] >= 0.85


def test_verified_public_token_maps_to_public_role(public_token):
    principal = authenticate_token(public_token)
    assert principal.roles == ["public"]
