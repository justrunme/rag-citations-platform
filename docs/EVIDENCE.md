# Evidence

## v0.2.0 verification

Verified GitHub Actions CI results from 2026-12-30.

- Release / PR: v0.2.0 (PR #3: https://github.com/justrunme/rag-citations-platform/pull/3)
- Date: 2026-12-30
- Environment: GitHub Actions ubuntu-latest, Python 3.12, PyJWT + RSA-2048 JWKS test issuer, official Python mcp SDK, CPU sentence-transformers (all-MiniLM-L6-v2), Docker Engine
- PR CI Run URL: https://github.com/justrunme/rag-citations-platform/actions/runs/52842872326
- Jobs:
  - quality-and-eval: success (ruff passed, mypy passed across 11 source files, 32 pytest passed, wheel built, eval/run_eval.py bm25 passed, eval/leak_suite.py --max-leaks 0 passed, official MCP SDK smoke passed)
  - hybrid-eval: success (1m18s, ran both BM25 and local sentence-transformers hybrid backend)
  - docker-and-manifests: success (HTTP 401 verified without JWT and with forged JWT; HTTP 200 with grounded citation verified with signed public JWT)

### Verified metrics

23 indexed ACL documents, 95 chunks, 1 missing-ACL document rejected at index time.

Retrieval comparison (`eval/run_eval.py --backend both`):

- bm25: hit_at_1=1.0, hit_at_3=1.0, mrr=1.0, citation_rate=1.0, abstention_accuracy=1.0
- hybrid: hit_at_1=1.0, hit_at_3=1.0, mrr=1.0, citation_rate=1.0, abstention_accuracy=1.0
- Artifact hybrid-eval-report uploaded (3133 bytes)

Adversarial JWT/ACL leak suite (`eval/leak_suite.py`):

- total_attack_cases=20, leak_count=0, unauthorized_citations=0, blocked_attempts=20, authorized_recall=1.0, missing_acl_denied=True

Scope note: metrics apply to the 23 indexed documents and 25+ question eval / 20-case leak suites in this repository. CI uses an ephemeral RSA-2048 JWKS test issuer while production deployments point RAG_JWKS_URL at an enterprise OIDC provider.

## v0.1.0 verification

Verified GitHub Actions CI results from 2026-12-30.

- Release / PR: v0.1.0 (PR #1: https://github.com/justrunme/rag-citations-platform/pull/1)
- Date: 2026-12-30
- Environment: GitHub Actions ubuntu-latest, Python 3.12, Docker Engine, BM25 backend
- CI run URL: https://github.com/justrunme/rag-citations-platform/actions/runs/52809276628
- Jobs:
  - test-and-eval: success (26 pytest tests passed, eval/run_eval.py passed, eval/leak_suite.py --max-leaks 0 passed, MCP stdio smoke passed)
  - docker-and-manifests: success (HTTP 403 verified when caller_roles omitted; HTTP 200 with grounded citation [1] on k8s-gpu-maintenance-pdb verified for caller_roles=["public"])

### Evaluation and adversarial leak suite metrics

Index:

- indexed_documents=13
- indexed_chunks=62
- skipped_missing_acl=unlabeled-no-acl-note

Retrieval eval:

- hit_at_1=1.0
- hit_at_3=1.0
- mrr=1.0
- citation_rate=1.0
- abstention_accuracy=1.0
- restricted_leak_count=0

Leak suite:

- total_attack_cases=14
- leak_count=0
- unauthorized_citations=0
- blocked_attempts=14
- authorized_recall=1.0
- missing_acl_denied=True

These metrics apply to the 13 indexed ACL-tagged documents (plus 1 missing-ACL document rejected at index time) and 14 adversarial attack cases using the BM25 backend. Caller roles are passed explicitly in API/MCP calls and require an upstream identity layer in production.

Verified GitHub Actions CI run from 2026-12-30.

- Date: 2026-12-30
- Environment: GitHub Actions ubuntu-latest, Python 3.12, Docker Engine
- CI run URL: https://github.com/justrunme/rag-citations-platform/actions/runs/52790351940
- Jobs:
  - test-and-eval: success
  - docker-and-manifests: success

## Local install

Status: pending.

This update records the GitHub Actions run only. No local install transcript was collected.

```text
Pending. No local install transcript recorded.
```

## Pytest

Command:

```bash
pytest -v
```

Status: job `test-and-eval` succeeded. The full pytest transcript was not included in the verified facts for this run.

```text
Pending. No pytest transcript recorded.
```

## Evaluation harness

Command:

```bash
python eval/run_eval.py --min-hit3 0.85 --min-abstain 1.0 --json-out eval-report.json
```

Status: recorded from the verified CI run. Job `test-and-eval` succeeded.

```text
indexed_documents=10
indexed_chunks=50
skipped_restricted=internal-breakglass-credentials,internal-incident-draft
hit_at_1=1.0
hit_at_3=1.0
mrr=1.0
citation_rate=1.0
keyword_rate=1.0
abstention_accuracy=1.0
restricted_leak_count=0
backend=bm25
```

## HTTP smoke

Commands:

```bash
curl -sf http://127.0.0.1:8080/healthz
curl -sf -X POST http://127.0.0.1:8080/v1/answer \
  -H "Content-Type: application/json" \
  -d '{"query":"How does a PodDisruptionBudget interact with kubectl drain during GPU node maintenance?"}'
```

Status: live Docker container smoke test for `POST /v1/answer` was recorded from the verified CI run. Job `docker-and-manifests` succeeded. The `/healthz` payload was not included in the verified facts for this run.

```text
query: How does a PodDisruptionBudget interact with kubectl drain during GPU node maintenance?
grounded=true
abstained=false
backend=bm25
top_score=22.646228
inline citation marker [1] referencing doc_id k8s-gpu-maintenance-pdb
```

`/healthz` remains pending. No health payload transcript was recorded.

## Container build

Command:

```bash
docker build -t rag-citations-platform:local .
```

Status: job `docker-and-manifests` succeeded. The Docker build log was not included in the verified facts for this run.

```text
Pending. No container build transcript recorded.
```

## Kubernetes manifest validation

Status: job `docker-and-manifests` succeeded. The manifest validation log was not included in the verified facts for this run.

```text
Pending. No Kubernetes validation transcript recorded.
```

## Notes

These numbers apply to the 10-document public corpus and 18-question evaluation set in this repository using the BM25 backend. Optional sentence-transformers hybrid mode was not run in CI.

Fill this document only with output from commands that actually ran. If a step was skipped, leave it pending and say why.
