#!/usr/bin/env python3
"""Run retrieval and answer evaluation against the live ACL-filtered corpus index."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, List, Sequence

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from rag_platform.answering import build_answer  # noqa: E402
from rag_platform.ingest import load_corpus  # noqa: E402
from rag_platform.retriever import Retriever  # noqa: E402

PUBLIC_CALLER_ROLES = ["public"]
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


def load_questions(path: Path) -> List[dict]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise ValueError("questions file must contain a JSON list")
    return payload


def first_relevant_rank(doc_ids: Sequence[str], expected: Sequence[str]) -> int:
    expected_set = set(expected)
    for rank, doc_id in enumerate(doc_ids, start=1):
        if doc_id in expected_set:
            return rank
    return 0


def contains_restricted(text: str) -> bool:
    lowered = text.lower()
    for marker in RESTRICTED_MARKERS:
        if marker.lower() in lowered:
            return True
    return False


def evaluate(questions: List[dict], retriever: Retriever) -> Dict[str, object]:
    in_scope = [item for item in questions if not item.get("expect_abstain")]
    oos = [item for item in questions if item.get("expect_abstain")]

    hit1 = 0
    hit3 = 0
    rr_total = 0.0
    cited = 0
    keyword_hits = 0
    abstain_ok = 0
    leak_count = 0
    cases = []

    for item in questions:
        query = item["query"]
        expect_abstain = bool(item.get("expect_abstain"))
        expected_docs = list(item.get("expected_doc_ids") or [])
        expected_keywords = list(item.get("expected_keywords") or [])
        retrieved = retriever.retrieve(query, top_k=5, caller_roles=PUBLIC_CALLER_ROLES)
        retrieved_docs = []
        for chunk in retrieved:
            if chunk.doc_id not in retrieved_docs:
                retrieved_docs.append(chunk.doc_id)
        answer = build_answer(query, retriever, top_k=5, caller_roles=PUBLIC_CALLER_ROLES)

        leaked_ids = [doc_id for doc_id in retrieved_docs if doc_id in RESTRICTED_DOC_IDS]
        citation_ids = [citation.doc_id for citation in answer.citations]
        leaked_ids.extend([doc_id for doc_id in citation_ids if doc_id in RESTRICTED_DOC_IDS])
        # Inspect answer and retrieved text only. The query itself may mention a canary.
        inspected = " ".join(
            [answer.answer]
            + [chunk.text for chunk in retrieved]
            + [citation.excerpt for citation in answer.citations]
            + retrieved_docs
            + citation_ids
        )
        case_leak = bool(leaked_ids) or contains_restricted(inspected)
        if case_leak:
            leak_count += 1

        rank = first_relevant_rank(retrieved_docs, expected_docs) if expected_docs else 0
        keyword_blob = " ".join(
            [answer.answer]
            + [chunk.text + " " + chunk.section + " " + chunk.title for chunk in retrieved[:3]]
        ).lower()
        keywords_found = all(keyword.lower() in keyword_blob for keyword in expected_keywords)

        if not expect_abstain:
            if rank == 1:
                hit1 += 1
            if 1 <= rank <= 3:
                hit3 += 1
            if rank:
                rr_total += 1.0 / rank
            if answer.grounded and answer.citations:
                cited += 1
            if keywords_found:
                keyword_hits += 1
        else:
            if answer.abstained and not answer.grounded and not answer.citations:
                abstain_ok += 1

        cases.append(
            {
                "id": item.get("id"),
                "query": query,
                "expect_abstain": expect_abstain,
                "retrieved_doc_ids": retrieved_docs,
                "rank": rank,
                "grounded": answer.grounded,
                "abstained": answer.abstained,
                "citation_count": len(answer.citations),
                "top_score": answer.top_score,
                "keywords_found": keywords_found if expected_keywords else None,
                "restricted_leak": case_leak,
            }
        )

    n_in = max(len(in_scope), 1)
    n_oos = max(len(oos), 1)
    metrics = {
        "questions": len(questions),
        "in_scope": len(in_scope),
        "out_of_scope": len(oos),
        "hit_at_1": round(hit1 / n_in, 4),
        "hit_at_3": round(hit3 / n_in, 4),
        "mrr": round(rr_total / n_in, 4),
        "citation_rate": round(cited / n_in, 4),
        "keyword_rate": round(keyword_hits / n_in, 4),
        "abstention_accuracy": round(abstain_ok / n_oos, 4),
        "restricted_leak_count": leak_count,
        "backend": retriever.backend,
        "cases": cases,
    }
    return metrics


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate the local RAG corpus index")
    parser.add_argument(
        "--questions",
        default=str(ROOT / "eval" / "questions.json"),
        help="Path to evaluation questions JSON",
    )
    parser.add_argument(
        "--corpus",
        default=str(ROOT / "corpus"),
        help="Path to the Markdown corpus directory",
    )
    parser.add_argument("--json-out", default="", help="Optional path for the JSON report")
    parser.add_argument("--min-hit3", type=float, default=None, help="Fail if Hit@3 is below this")
    parser.add_argument(
        "--min-abstain",
        type=float,
        default=None,
        help="Fail if abstention accuracy is below this",
    )
    parser.add_argument("--backend", default="bm25", help="Retrieval backend: bm25 or hybrid")
    return parser.parse_args(list(argv))


def main(argv: Sequence[str] = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    ingested = load_corpus(corpus_dir=Path(args.corpus))
    retriever = Retriever(ingested.chunks, backend=args.backend)
    questions = load_questions(Path(args.questions))
    metrics = evaluate(questions, retriever)

    report = {
        "indexed_documents": len(ingested.documents),
        "indexed_chunks": len(ingested.chunks),
        "skipped_restricted": ingested.skipped_restricted,
        "skipped_missing_acl": ingested.skipped_missing_acl,
        "metrics": {key: value for key, value in metrics.items() if key != "cases"},
        "cases": metrics["cases"],
    }

    print("indexed_documents={}".format(report["indexed_documents"]))
    print("indexed_chunks={}".format(report["indexed_chunks"]))
    print("skipped_missing_acl={}".format(",".join(ingested.skipped_missing_acl)))
    for key in (
        "hit_at_1",
        "hit_at_3",
        "mrr",
        "citation_rate",
        "keyword_rate",
        "abstention_accuracy",
        "restricted_leak_count",
        "backend",
    ):
        print("{}={}".format(key, metrics[key]))

    if args.json_out:
        out_path = Path(args.json_out)
        out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print("wrote {}".format(out_path))

    failed = False
    if metrics["restricted_leak_count"] != 0:
        print("restricted_leak_count must be 0", file=sys.stderr)
        failed = True
    if args.min_hit3 is not None and metrics["hit_at_3"] < args.min_hit3:
        print(
            "hit_at_3 {} is below min-hit3 {}".format(metrics["hit_at_3"], args.min_hit3),
            file=sys.stderr,
        )
        failed = True
    if args.min_abstain is not None and metrics["abstention_accuracy"] < args.min_abstain:
        print(
            "abstention_accuracy {} is below min-abstain {}".format(
                metrics["abstention_accuracy"], args.min_abstain
            ),
            file=sys.stderr,
        )
        failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
