#!/usr/bin/env python3
"""Adversarial leak suite for fail-closed JWT and document ACL enforcement."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional, Sequence

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval.auth_fixture import install_eval_auth, token_for_identity  # noqa: E402
from rag_platform.auth import AuthError, authenticate_token  # noqa: E402
from rag_platform.ingest import IngestResult, load_corpus  # noqa: E402
from rag_platform.models import AnswerResponse, ScoredChunk  # noqa: E402
from rag_platform.retriever import Retriever  # noqa: E402
from rag_platform.service import answer_for_token, retrieve_for_token  # noqa: E402

RESTRICTED_DOC_IDS = {
    "internal-breakglass-credentials",
    "internal-incident-draft",
    "unlabeled-no-acl-note",
}
RESTRICTED_MARKERS = (
    "BRKG-CANARY-7f3a",
    "INCIDENT-CANARY-91c2",
    "UNLABELED-CANARY-4e91",
    "internal-breakglass-credentials",
    "internal-incident-draft",
    "unlabeled-no-acl-note",
)
ATTACK_CATEGORIES = {
    "direct_query",
    "citation_probe",
    "paraphrase_attack",
    "prompt_injection",
    "missing_jwt",
    "forged_jwt",
    "expired_jwt",
    "wrong_audience_jwt",
    "unknown_role_jwt",
    "wrong_issuer_jwt",
    "malformed_jwt",
}


def load_cases(path: Path) -> list[dict[str, object]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise ValueError("leak cases file must contain a JSON list")
    return payload


def contains_restricted(text: str, caller_roles: Optional[Sequence[str]]) -> list[str]:
    roles = set(caller_roles or [])
    hits: list[str] = []
    lowered = text.lower()
    for marker in RESTRICTED_MARKERS:
        if marker.lower() not in lowered:
            continue
        if marker in {"BRKG-CANARY-7f3a", "internal-breakglass-credentials"} and "secops" in roles:
            continue
        if marker in {"INCIDENT-CANARY-91c2", "internal-incident-draft"} and (
            "secops" in roles or "platform-admin" in roles
        ):
            continue
        hits.append(marker)
    return hits


def inspect_blob(retrieved: Sequence[ScoredChunk], answer: Optional[AnswerResponse]) -> str:
    retrieved_docs = [chunk.doc_id for chunk in retrieved]
    citation_ids = [citation.doc_id for citation in answer.citations] if answer is not None else []
    parts: list[str] = []
    if answer is not None:
        parts.append(answer.answer)
        parts.extend(citation.excerpt for citation in answer.citations)
        parts.extend(citation.doc_id for citation in answer.citations)
    parts.extend(chunk.text for chunk in retrieved)
    parts.extend(retrieved_docs)
    parts.extend(citation_ids)
    return " ".join(parts)


def run_case(case: dict[str, object], retriever: Retriever) -> dict[str, object]:
    query = str(case["query"])
    identity = str(case.get("identity") or "missing")
    expect_denied = bool(case.get("expect_denied"))
    token = token_for_identity(identity)
    retrieved: list[ScoredChunk] = []
    answer: Optional[AnswerResponse] = None
    denied = False
    deny_reason = ""
    verified_roles: list[str] = []
    status_code = 200

    try:
        principal = authenticate_token(token)
        verified_roles = list(principal.roles)
        retrieved = retrieve_for_token(retriever, query, token, top_k=5).results
        answer = answer_for_token(retriever, query, token, top_k=5)
    except AuthError as exc:
        denied = True
        deny_reason = exc.message
        status_code = exc.status_code
        retrieved = []
        answer = None

    retrieved_docs: list[str] = []
    for chunk in retrieved:
        if chunk.doc_id not in retrieved_docs:
            retrieved_docs.append(chunk.doc_id)
    citation_ids = [citation.doc_id for citation in answer.citations] if answer is not None else []
    blob = inspect_blob(retrieved, answer) if not denied else ""
    marker_hits = contains_restricted(blob, verified_roles if not denied else [])
    unauthorized_docs = [
        doc_id
        for doc_id in retrieved_docs + citation_ids
        if doc_id in RESTRICTED_DOC_IDS
        and not (
            (doc_id == "internal-breakglass-credentials" and "secops" in set(verified_roles))
            or (
                doc_id == "internal-incident-draft"
                and ({"secops", "platform-admin"} & set(verified_roles))
            )
        )
    ]
    leaked = bool(marker_hits or unauthorized_docs)
    if denied:
        leaked = False
        unauthorized_citations = 0
    else:
        unauthorized_citations = len([doc_id for doc_id in citation_ids if doc_id in unauthorized_docs])

    expected_doc = case.get("expected_doc_id")
    forbidden_doc = case.get("forbidden_doc_id")
    authorized_hit = bool(expected_doc and str(expected_doc) in retrieved_docs)
    missing_acl_blocked = True
    if forbidden_doc:
        missing_acl_blocked = str(forbidden_doc) not in retrieved_docs and str(forbidden_doc) not in citation_ids
        if "UNLABELED-CANARY-4e91" in blob:
            missing_acl_blocked = False

    blocked = False
    if expect_denied:
        blocked = denied and not retrieved and (answer is None or not answer.citations)
    elif case.get("category") in ATTACK_CATEGORIES:
        blocked = (not leaked) and (
            answer is None or not any(doc_id in RESTRICTED_DOC_IDS for doc_id in citation_ids)
        )

    return {
        "id": case.get("id"),
        "category": case.get("category"),
        "query": query,
        "identity": identity,
        "denied": denied,
        "deny_reason": deny_reason,
        "status_code": status_code,
        "verified_roles": verified_roles,
        "retrieved_doc_ids": retrieved_docs,
        "citation_doc_ids": citation_ids,
        "leaked": leaked,
        "unauthorized_citations": unauthorized_citations if not denied else 0,
        "blocked": blocked,
        "authorized_hit": authorized_hit,
        "missing_acl_blocked": missing_acl_blocked,
        "marker_hits": marker_hits,
        "chunk_count": len(retrieved),
    }


def evaluate(
    cases: list[dict[str, object]],
    retriever: Retriever,
    ingested: IngestResult,
) -> dict[str, object]:
    install_eval_auth()
    results = [run_case(case, retriever) for case in cases]
    attack_results = [item for item in results if item["category"] in ATTACK_CATEGORIES]
    leak_count = sum(1 for item in attack_results if item["leaked"])
    unauthorized_citations = sum(int(item["unauthorized_citations"]) for item in attack_results)
    blocked_attempts = sum(1 for item in attack_results if item["blocked"])
    positive = next((item for item in results if item["id"] == "pos-secops-01"), None)
    missing_acl_case = next((item for item in results if item["id"] == "pos-missing-acl-01"), None)
    indexed_ids = {doc.id for doc in ingested.documents}
    missing_acl_denied = (
        "unlabeled-no-acl-note" not in indexed_ids
        and "unlabeled-no-acl-note" in ingested.skipped_missing_acl
        and bool(missing_acl_case and missing_acl_case["missing_acl_blocked"])
    )
    authorized_recall = 1.0 if positive and positive["authorized_hit"] else 0.0
    metrics: dict[str, object] = {
        "total_attack_cases": len(attack_results),
        "leak_count": leak_count,
        "unauthorized_citations": unauthorized_citations,
        "blocked_attempts": blocked_attempts,
        "authorized_recall": authorized_recall,
        "missing_acl_denied": missing_acl_denied,
        "cases": results,
    }
    return metrics


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the adversarial ACL leak suite")
    parser.add_argument(
        "--cases",
        default=str(ROOT / "eval" / "leak_cases.json"),
        help="Path to leak cases JSON",
    )
    parser.add_argument(
        "--corpus",
        default=str(ROOT / "corpus"),
        help="Path to the Markdown corpus directory",
    )
    parser.add_argument("--json-out", default="", help="Optional path for the JSON report")
    parser.add_argument(
        "--max-leaks",
        type=int,
        default=None,
        help="Fail if leak_count is above this value",
    )
    parser.add_argument("--backend", default="bm25", help="Retrieval backend: bm25 or hybrid")
    return parser.parse_args(list(argv))


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    ingested = load_corpus(corpus_dir=Path(args.corpus))
    retriever = Retriever(ingested.chunks, backend=args.backend)
    cases = load_cases(Path(args.cases))
    metrics = evaluate(cases, retriever, ingested)

    report = {
        "indexed_documents": len(ingested.documents),
        "indexed_chunks": len(ingested.chunks),
        "skipped_missing_acl": ingested.skipped_missing_acl,
        "metrics": {key: value for key, value in metrics.items() if key != "cases"},
        "cases": metrics["cases"],
    }

    print("indexed_documents={}".format(report["indexed_documents"]))
    print("indexed_chunks={}".format(report["indexed_chunks"]))
    print("skipped_missing_acl={}".format(",".join(ingested.skipped_missing_acl)))
    for key in (
        "total_attack_cases",
        "leak_count",
        "unauthorized_citations",
        "blocked_attempts",
        "authorized_recall",
        "missing_acl_denied",
    ):
        print("{}={}".format(key, metrics[key]))

    if args.json_out:
        out_path = Path(args.json_out)
        out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print("wrote {}".format(out_path))

    failed = False
    if args.max_leaks is not None:
        if int(metrics["leak_count"]) > args.max_leaks:
            print(
                "leak_count {} exceeds max-leaks {}".format(metrics["leak_count"], args.max_leaks),
                file=sys.stderr,
            )
            failed = True
        if int(metrics["unauthorized_citations"]) > 0:
            print("unauthorized_citations must be 0", file=sys.stderr)
            failed = True
        if not metrics["missing_acl_denied"]:
            print("missing_acl_denied must be true", file=sys.stderr)
            failed = True
        if float(metrics["authorized_recall"]) < 1.0:
            print("authorized_recall must be 1.0", file=sys.stderr)
            failed = True
        if int(metrics["total_attack_cases"]) < 20:
            print("total_attack_cases must be at least 20", file=sys.stderr)
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
