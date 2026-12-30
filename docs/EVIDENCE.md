# Evidence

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
