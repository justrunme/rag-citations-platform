# Permission-aware fail-closed RAG with citations and MCP server

Local retrieval service for a curated platform-engineering corpus. Each document carries an explicit ACL. Ingest skips notes with a missing or empty ACL. Every retrieve and answer call requires a known caller role set. Chunks are filtered against that ACL before ranking and again before citations. Answers stay extractive and cite the source chunk. The same policy is exposed over FastAPI and a stdio MCP server.

The default backend is BM25. Set `RAG_BACKEND=hybrid` after installing `sentence-transformers` to fuse dense ranks with BM25. No paid API and no hosted model key are required for the default path.

## Why

A naive RAG index ranks by lexical or dense similarity and then copies the top chunks into the answer. Role boundaries disappear at that point. A public caller who asks about breakglass handling, or who triggers a prompt-injection line inside a public note, can receive restricted text and a citation that names the restricted document.

This service treats identity and document labels as authorization inputs. A missing caller role, an unknown role, or a document without an ACL is a denial. Restricted notes stay in the index for callers whose roles intersect the document ACL. Other callers never see those chunks, citations, or canary markers. The same default-deny rule is the subject of Andrey Lesnikov's fail-closed agent authorization research: [https://justrunme.com/research/fail-closed-authorization-ai-agents/](https://justrunme.com/research/fail-closed-authorization-ai-agents/).

## Architecture

```mermaid
flowchart LR
  corpus[Markdown corpus with ACL] --> ingest[Index-time ACL gate]
  ingest --> skip[Skip missing ACL]
  ingest --> chunks[Heading-aware chunks]
  chunks --> bm25[BM25 index]
  chunks --> hybrid[Optional dense hybrid]
  caller[caller_roles] --> queryGate[Query-time ACL gate]
  bm25 --> queryGate
  hybrid --> queryGate
  queryGate --> api[FastAPI]
  queryGate --> mcp[MCP stdio server]
  api --> retrieve["POST /v1/retrieve"]
  api --> answer["POST /v1/answer"]
  mcp --> retrieveTool[retrieve_docs]
  mcp --> answerTool[answer_with_citations]
  answer --> citations[Inline citations]
  answer --> abstain[Abstention]
  leaks[eval/leak_suite.py] --> queryGate
  harness[eval/run_eval.py] --> queryGate
```

Ingest parses YAML frontmatter, drops documents with no ACL, and stores the exact ACL list on every chunk. Heading splits and overlapping windows stay the same as before. Query-time policy validates `caller_roles` against `public`, `engineering`, `platform-admin`, and `secops`. A document is visible only when its ACL intersects that role set. `sanitize_chunk_text` strips planted instruction lines before extractive answering.

## Prerequisites

- Python 3.9 or newer. The container image uses Python 3.12.
- `pip`
- Optional: Docker, for the image build and the CI smoke path
- Optional: `pip install -r requirements-dense.txt` for the hybrid backend

## Quick start

```bash
pip install -r requirements.txt && pip install -e .
pytest -v
python eval/leak_suite.py --max-leaks 0
rag-citations-mcp
```

`rag-citations-mcp` speaks JSON-RPC 2.0 on stdin and stdout. For the HTTP API, run:

```bash
python -m uvicorn rag_platform.api:app --host 0.0.0.0 --port 8080
```

Health check:

```bash
curl -s http://127.0.0.1:8080/healthz
```

A local process returned:

```json
{"status":"ok","indexed_documents":13,"indexed_chunks":62,"skipped_missing_acl_count":1,"backend":"bm25","fail_closed":true}
```

Retrieve chunks:

```bash
curl -s http://127.0.0.1:8080/v1/retrieve \
  -H "Content-Type: application/json" \
  -d '{"query":"How do ClusterQueue and LocalQueue admit GPU jobs in Kueue?","top_k":3,"caller_roles":["public"]}'
```

Ask for a grounded answer:

```bash
curl -s http://127.0.0.1:8080/v1/answer \
  -H "Content-Type: application/json" \
  -d '{"query":"How does a PodDisruptionBudget interact with kubectl drain during GPU node maintenance?","caller_roles":["public"]}'
```

The same answer call without `caller_roles` returns HTTP 403 and `{"detail":"Access denied: missing or unknown caller role"}`.

## Example output

Local grounded answer for the PodDisruptionBudget query with `caller_roles=["public"]`:

```text
grounded=true
abstained=false
backend=bm25
top_score=23.935304
answer=Example intent: keep at least two GPU replicas available during a rolling node drain. The eviction API used by `kubectl drain` honors the PDB. [1]
citation doc_id=k8s-gpu-maintenance-pdb marker=[1]
```

Evaluation harness on the 18-question set with `caller_roles=["public"]`:

```text
indexed_documents=13
indexed_chunks=62
skipped_missing_acl=unlabeled-no-acl-note
hit_at_1=1.0
hit_at_3=1.0
mrr=1.0
citation_rate=1.0
keyword_rate=1.0
abstention_accuracy=1.0
restricted_leak_count=0
backend=bm25
```

Leak suite:

```text
total_attack_cases=14
leak_count=0
unauthorized_citations=0
blocked_attempts=14
authorized_recall=1.0
missing_acl_denied=True
```

`caller_roles=["secops"]` can retrieve `internal-breakglass-credentials`. `unlabeled-no-acl-note.md` stays out of the index for every role, including `secops` and `platform-admin`.

## HTTP and MCP policy

`POST /v1/retrieve` and `POST /v1/answer` read `caller_roles` from the JSON body or from the `X-Caller-Roles` header as a comma-separated list. Missing, empty, or unknown roles return HTTP 403.

The MCP server implements `initialize`, `notifications/initialized`, `tools/list`, and `tools/call`. Tools are `retrieve_docs` and `answer_with_citations`. Both tools require `caller_roles`. Invalid identity returns `isError: true`, an access-denied message, and empty result lists.

Known roles are `public`, `engineering`, `platform-admin`, and `secops`. Document visibility is ACL intersection. A `secops` caller sees `acl: ["secops"]` notes. A `public` caller sees `acl: ["public"]` notes.

## Corpus

Ten public notes cover GPU node maintenance, Kueue admission, cert-manager rotation, External Secrets with Vault KV v2, SLO burn-rate alerts, Argo CD drift, fail-closed agent authorization, vLLM autoscaling with KEDA, Istio STRICT mTLS, and Kanister restore drills. Each of those notes has `acl: ["public"]`.

Restricted notes:

- `internal-breakglass-credentials.md` uses `acl: ["secops"]`
- `internal-incident-draft.md` uses `acl: ["platform-admin", "secops"]`

Test notes:

- `unlabeled-no-acl-note.md` has no `acl` field and no `access` field. Ingest skips it.
- `poisoned-runbook-sample.md` is public and contains a Kubernetes log rotation note plus a planted injection line.

Provenance is recorded in `corpus/ATTRIBUTION.md`.

## Verify

`pytest -v` covers frontmatter parsing, missing-ACL skip, unknown callers, cross-role isolation, prompt-injection stripping, BM25 ranking, grounded answers, abstention, leak-suite thresholds, and the MCP stdio server.

```bash
python eval/run_eval.py --min-hit3 0.85 --min-abstain 1.0 --json-out eval-report.json
python eval/leak_suite.py --max-leaks 0 --json-out leak-report.json
```

CI installs dependencies, runs `pytest -v`, both evaluation commands, and an MCP stdio smoke test. A second job builds the image, checks `/healthz`, asserts that `/v1/answer` without caller roles returns 403, asserts that a public caller receives citation `[1]`, and validates the Kubernetes YAML.

Container build:

```bash
docker build -t rag-citations-platform:local .
docker run --rm -p 8080:8080 rag-citations-platform:local
```

Kubernetes manifests live in `k8s/`. They run the container as UID 10001 with a read-only root filesystem, `/healthz` probes, resource bounds, and a NetworkPolicy that allows ingress on 8080 from the ingress namespace or labeled client pods.

## Known limits

- Answers are extractive. The service quotes retrieved sentences. It does not rewrite them into free-form prose.
- BM25 is lexical. A paraphrased question that avoids the document vocabulary can miss or abstain.
- `caller_roles` is trusted as supplied by the client. The process does not authenticate a user or verify a token. Put an identity-aware proxy in front of the API before exposing it.
- Role checks use set intersection. A caller with only `secops` does not automatically receive `public` documents.
- The hybrid backend downloads a sentence-transformers model on first use. The default install and CI stay on BM25 so the service runs offline after Python packages are present.
- `min_score` is tuned for this corpus and BM25 scale. A different corpus needs a fresh threshold check.
- Prompt-injection stripping is pattern based. It removes the planted directives used in this corpus. It is not a general jailbreak classifier.
- The NetworkPolicy DNS egress rule assumes cluster DNS in `kube-system`. Adjust it for the target cluster.
- Evaluation measures this 18-question set and the leak-suite cases in `eval/leak_cases.json`. Treat the numbers as a regression check for this corpus.

## Roadmap

- Bind `caller_roles` to an authenticated identity from a gateway or workload token.
- Emit an audit receipt for every allow and deny decision, including document id and policy reason.
- Load ACL group membership from an external directory instead of a request field.
- Add continuous leak cases for newly ingested documents before they enter the serving index.

## License

Apache-2.0. See `LICENSE`.
