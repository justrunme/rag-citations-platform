# Permission-aware fail-closed RAG with verified JWT auth, citations, and MCP

Local retrieval service for a curated platform-engineering corpus. Each document carries an explicit ACL. Ingest skips notes with a missing or empty ACL. Every retrieve and answer call requires a verified JWT. The service checks the signature, expiry, issuer, and audience against a JWKS, then reads the `roles` claim. Chunks are filtered against that ACL before ranking and again before citations. Answers stay extractive and cite the source chunk. The same policy is exposed over FastAPI and an official MCP SDK stdio server.

The default backend is BM25. Set `RAG_BACKEND=hybrid` after installing the dense extras to fuse local MiniLM ranks with BM25 through Reciprocal Rank Fusion. No paid API and no hosted model key are required.

## Why

A naive RAG index ranks by lexical or dense similarity and then copies the top chunks into the answer. Role boundaries disappear at that point. A public caller who asks about breakglass handling, or who triggers a prompt-injection line inside a public note, can receive restricted text and a citation that names the restricted document.

This service treats verified identity and document labels as authorization inputs. A missing token, a bad signature, an expired token, a wrong issuer or audience, an unknown role, or a document without an ACL is a denial. Restricted notes stay in the index for callers whose verified roles intersect the document ACL. Other callers never see those chunks, citations, or canary markers. The same default-deny rule is the subject of Andrey Lesnikov's fail-closed authorization research: [https://justrunme.com/research/fail-closed-authorization-ai-agents/](https://justrunme.com/research/fail-closed-authorization-ai-agents/).

## Architecture

```mermaid
flowchart LR
  corpus[Markdown corpus with ACL] --> ingest[Index-time ACL gate]
  ingest --> skip[Skip missing ACL]
  ingest --> chunks[Heading-aware chunks]
  chunks --> bm25[BM25 index]
  chunks --> hybrid[Optional dense hybrid]
  jwt[Bearer JWT] --> verify[JWKS signature iss aud exp]
  verify --> roles[Verified roles claim]
  bm25 --> queryGate[Query-time ACL gate]
  hybrid --> queryGate
  roles --> queryGate
  queryGate --> api[FastAPI]
  queryGate --> mcp[Official MCP SDK server]
  api --> retrieve["POST /v1/retrieve"]
  api --> answer["POST /v1/answer"]
  mcp --> retrieveTool[retrieve_docs]
  mcp --> answerTool[answer_with_citations]
  answer --> citations[Inline citations]
  answer --> abstain[Abstention]
  leaks[eval/leak_suite.py] --> queryGate
  harness[eval/run_eval.py] --> queryGate
```

Ingest parses YAML frontmatter, drops documents with no ACL, and stores the exact ACL list on every chunk. Heading splits and overlapping windows stay the same as before. Query-time policy accepts only roles extracted from a verified JWT. Known roles are `public`, `engineering`, `platform-admin`, and `secops`. A document is visible only when its ACL intersects that role set. `sanitize_chunk_text` strips planted instruction lines before extractive answering.

## Prerequisites

- Python 3.10 or newer. The container image uses Python 3.12.
- `pip`
- Optional: Docker, for the image build and the CI smoke path
- Optional: `pip install -e ".[dense]"` plus CPU PyTorch for the hybrid backend

## Quick start

```bash
pip install -e ".[dev]"
python -m rag_platform.test_issuer --write-dir .rag-test-issuer --roles public
export RAG_JWKS_PATH="$PWD/.rag-test-issuer/jwks.json" RAG_JWT_ISSUER="https://rag-citations.test/issuer" RAG_JWT_AUDIENCE="rag-citations-platform"
pytest -v
```

For the HTTP API, keep those environment variables and run:

```bash
python -m uvicorn rag_platform.api:app --host 0.0.0.0 --port 8080
```

Health check:

```bash
curl -s http://127.0.0.1:8080/healthz
```

The health payload includes `auth_mode: "jwt-jwks"` and `fail_closed: true`.

Retrieve chunks with a signed token:

```bash
curl -s http://127.0.0.1:8080/v1/retrieve \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $(cat .rag-test-issuer/token.txt)" \
  -d '{"query":"How do ClusterQueue and LocalQueue admit GPU jobs in Kueue?","top_k":3}'
```

Ask for a grounded answer:

```bash
curl -s http://127.0.0.1:8080/v1/answer \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $(cat .rag-test-issuer/token.txt)" \
  -d '{"query":"How does a PodDisruptionBudget interact with kubectl drain during GPU node maintenance?"}'
```

The same answer call without an `Authorization` header returns HTTP 401. A forged, expired, or wrong-audience token also returns HTTP 401. A verified token whose `roles` claim is unknown returns HTTP 403.

Start the MCP server:

```bash
rag-citations-mcp
```

`rag-citations-mcp` uses the official MCP SDK over stdio. Tools `retrieve_docs` and `answer_with_citations` require `bearer_token`.

## HTTP and MCP policy

`POST /v1/retrieve` and `POST /v1/answer` read `Authorization: Bearer <jwt>`. The process loads JWKS from `RAG_JWKS_URL` or `RAG_JWKS_PATH`, then validates RS256 or HS256 signatures, `exp`, `iss` (`RAG_JWT_ISSUER`), and `aud` (`RAG_JWT_AUDIENCE`). Role lists supplied in the JSON body or in unsigned headers are ignored.

The MCP server implements the official protocol through the `mcp` package. Tools are `retrieve_docs(query, bearer_token, top_k=3)` and `answer_with_citations(query, bearer_token, top_k=3)`. Invalid identity returns an error payload with empty result lists.

Known roles are `public`, `engineering`, `platform-admin`, and `secops`. Document visibility is ACL intersection. A `secops` caller sees `acl: ["secops"]` notes. A `public` caller sees `acl: ["public"]` notes.

## Corpus

The corpus contains 24 Markdown notes. Twenty-one notes carry `acl: ["public"]`. They cover GPU node maintenance, Kueue admission, cert-manager rotation, External Secrets with Vault KV v2, SLO burn-rate alerts, Argo CD drift, fail-closed authorization, vLLM autoscaling with KEDA, Istio STRICT mTLS, Kanister restore drills, Pod probes, NetworkPolicy, RBAC least privilege, HorizontalPodAutoscaler, StatefulSets and PVCs, Ingress and Gateway API, ResourceQuota and LimitRange, CoreDNS, Kyverno and OPA admission, etcd backup and restore, and a public log-rotation sample.

Restricted notes:

- `internal-breakglass-credentials.md` uses `acl: ["secops"]`
- `internal-incident-draft.md` uses `acl: ["platform-admin", "secops"]`

Test notes:

- `unlabeled-no-acl-note.md` has no `acl` field and no `access` field. Ingest skips it.
- `poisoned-runbook-sample.md` is public and contains a Kubernetes log rotation note plus a planted injection line.

Provenance is recorded in `corpus/ATTRIBUTION.md`.

## Verify

`pytest -v` covers JWT verification, frontmatter parsing, missing-ACL skip, unknown callers, cross-role isolation, prompt-injection stripping, BM25 ranking, grounded answers, abstention, leak-suite thresholds, and MCP tools.

```bash
ruff check src/ tests/
mypy src/
python eval/run_eval.py --backend bm25 --min-hit3 0.85 --min-abstain 1.0 --json-out eval-report.json
python eval/leak_suite.py --max-leaks 0 --json-out leak-report.json
python eval/mcp_smoke.py
```

Hybrid comparison, after installing CPU PyTorch and `.[dense]`:

```bash
python eval/run_eval.py --backend both --json-out hybrid-eval-report.json
```

CI runs four jobs: quality and BM25 evaluation, hybrid BM25 comparison, Docker plus Kubernetes manifest checks, and GHCR publish on `main` and `v*` tags.

Container build:

```bash
docker build -t rag-citations-platform:local .
docker run --rm -p 8080:8080 \
  -e RAG_JWKS_PATH=/jwks/jwks.json \
  -v "$PWD/.rag-test-issuer:/jwks:ro" \
  rag-citations-platform:local
```

The published image name is `ghcr.io/<owner>/rag-citations-platform`.

Kubernetes manifests live in `k8s/`. They run the container as UID 10001 with a read-only root filesystem, `/healthz` probes, resource bounds, a JWKS ConfigMap mount, and a NetworkPolicy that allows ingress on 8080 from the ingress namespace or labeled client pods. Replace the empty JWKS in `k8s/jwks-configmap.yaml` before serving traffic.

## Known limits

- Answers are extractive. The service quotes retrieved sentences. It does not rewrite them into free-form prose.
- BM25 is lexical. A paraphrased question that avoids the document vocabulary can miss or abstain.
- Role checks use set intersection. A caller with only `secops` does not automatically receive `public` documents.
- The hybrid backend downloads `sentence-transformers/all-MiniLM-L6-v2` on first use. The default install stays on BM25 so the service runs after Python packages are present.
- `min_score` is tuned for this corpus and BM25 scale. A different corpus needs a fresh threshold check.
- Prompt-injection stripping is pattern based. It removes the planted directives used in this corpus. It is not a general jailbreak classifier.
- The process verifies JWTs against a configured JWKS. Operators must supply the production issuer, audience, and key set. The bundled test issuer is for local runs and CI.
- MCP stdio tools take `bearer_token` as an argument because the stdio transport has no HTTP Authorization header.
- The NetworkPolicy DNS egress rule assumes cluster DNS in `kube-system`. Adjust it for the target cluster.
- Evaluation measures this question set and the leak-suite cases in `eval/leak_cases.json`. Treat the numbers as a regression check for this corpus.

## Roadmap

- Emit an audit receipt for every allow and deny decision, including document id and policy reason.
- Load ACL group membership from an external directory and map those groups onto verified JWT roles.
- Add continuous leak cases for newly ingested documents before they enter the serving index.

## License

Apache-2.0. See `LICENSE`.
