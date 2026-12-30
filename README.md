# RAG citations platform

Local retrieval service for a curated platform-engineering corpus. The service ingests Markdown notes, indexes documents marked `access: public`, ranks chunks with BM25, and returns extractive answers with inline citations. Queries that miss the relevance threshold receive an explicit abstention. The default backend is BM25. Set `RAG_BACKEND=hybrid` after installing `sentence-transformers` to fuse dense ranks with BM25.

No paid API and no hosted model key are required for the default path.

## Architecture

```mermaid
flowchart LR
  corpus[Markdown corpus] --> ingest[Ingest and access filter]
  ingest --> chunks[Heading-aware chunks]
  chunks --> bm25[BM25 index]
  chunks --> hybrid[Optional dense hybrid]
  bm25 --> api[FastAPI]
  hybrid --> api
  api --> retrieve["POST /v1/retrieve"]
  api --> answer["POST /v1/answer"]
  answer --> citations[Inline citations]
  answer --> abstain[Abstention]
  harness[eval/run_eval.py] --> ingest
```

Ingest parses YAML frontmatter, drops internal documents in public mode, and splits each note on headings. Long sections are windowed with overlap. Each chunk keeps `doc_id`, title, section, `source_url`, `updated_at`, and owner.

The default retriever is pure Python BM25 with IDF weighting and a heading boost. When `RAG_BACKEND=hybrid` and `sentence-transformers` plus `numpy` are present, ranks from BM25 and cosine similarity are fused with Reciprocal Rank Fusion. If the dense packages are missing, the process logs a warning and stays on BM25.

Answering copies sentences from retrieved chunks that clear `min_score` and a minimum query-term overlap. Each excerpt ends with a marker such as `[1]` that maps to a structured citation. If the top score is below the threshold, the response sets `grounded` to false, returns the abstention message, and leaves citations empty.

## Prerequisites

- Python 3.9 or newer. The container image uses Python 3.12.
- `pip`
- Optional: Docker, for the image build and the CI smoke path
- Optional: `pip install -r requirements-dense.txt` for the hybrid backend

## Quick start

```bash
make install
make test
make eval
make run
```

The API listens on port 8080. Health check:

```bash
curl -s http://127.0.0.1:8080/healthz
```

Retrieve chunks:

```bash
curl -s http://127.0.0.1:8080/v1/retrieve \
  -H "Content-Type: application/json" \
  -d '{"query":"How do ClusterQueue and LocalQueue admit GPU jobs in Kueue?","top_k":3}'
```

Ask for a grounded answer:

```bash
curl -s http://127.0.0.1:8080/v1/answer \
  -H "Content-Type: application/json" \
  -d '{"query":"Which kubectl drain flags skip DaemonSet pods and delete emptyDir data on GPU nodes?"}'
```

Container build:

```bash
make docker-build
docker run --rm -p 8080:8080 rag-citations-platform:local
```

Kubernetes manifests live in `k8s/`. They run the container as UID 10001 with a read-only root filesystem, `/healthz` probes, resource bounds, and a NetworkPolicy that allows ingress on 8080 from the ingress namespace or labeled client pods.

## Verify

`make test` runs the pytest suite: frontmatter parsing, exclusion of internal documents, chunking, BM25 ranking, `/healthz`, `/v1/retrieve`, grounded `/v1/answer`, out-of-scope abstention, and eval thresholds.

`make eval` runs the 18-question harness and writes `eval-report.json`. The report includes Hit@1, Hit@3, MRR, citation rate, abstention accuracy, and `restricted_leak_count`. Leak count must stay 0. The two internal notes exist on disk so this check is meaningful. Public indexing skips them.

`make smoke` loads the FastAPI app in process and asserts health plus a cited answer.

CI installs dependencies, runs `pytest -v`, then:

```bash
python eval/run_eval.py --min-hit3 0.85 --min-abstain 1.0 --json-out eval-report.json
```

A second job builds the image, calls `/healthz` and `/v1/answer`, and validates the Kubernetes YAML.

## Corpus

Ten public notes cover GPU node maintenance, Kueue admission, cert-manager rotation, External Secrets with Vault KV v2, SLO burn-rate alerts, Argo CD drift, fail-closed agent authorization, vLLM autoscaling with KEDA, Istio STRICT mTLS, and Kanister restore drills. Two internal notes prove the access boundary. Provenance is recorded in `corpus/ATTRIBUTION.md`.

## Known limits

- Answers are extractive. The service quotes retrieved sentences. It does not rewrite them into free-form prose.
- BM25 is lexical. A paraphrased question that avoids the document vocabulary can miss or abstain.
- The hybrid backend downloads a sentence-transformers model on first use. The default install and CI stay on BM25 so the service runs offline after Python packages are present.
- `min_score` is tuned for this corpus and BM25 scale. A different corpus needs a fresh threshold check.
- Public mode excludes restricted documents at index time. The API serves that public index only.
- The NetworkPolicy DNS egress rule assumes cluster DNS in `kube-system`. Adjust it for the target cluster.
- Evaluation measures this 18-question set. Treat the numbers as a regression check for this corpus.

## License

Apache-2.0. See `LICENSE`.
