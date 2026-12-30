# Evidence

Pending CI verification run.

This file is a template for command output collected after CI and local verification. Replace each pending block with the real transcript from that run. Do not invent scores or test logs.

## Local install

Status: pending.

```text
Pending CI verification run
```

## Pytest

Command:

```bash
pytest -v
```

Status: pending.

```text
Pending CI verification run
```

## Evaluation harness

Command:

```bash
python eval/run_eval.py --min-hit3 0.85 --min-abstain 1.0 --json-out eval-report.json
```

Status: pending.

```text
Pending CI verification run
```

## HTTP smoke

Commands:

```bash
curl -sf http://127.0.0.1:8080/healthz
curl -sf -X POST http://127.0.0.1:8080/v1/answer \
  -H "Content-Type: application/json" \
  -d '{"query":"How does a PodDisruptionBudget interact with kubectl drain during GPU node maintenance?"}'
```

Status: pending.

```text
Pending CI verification run
```

## Container build

Command:

```bash
docker build -t rag-citations-platform:local .
```

Status: pending.

```text
Pending CI verification run
```

## Kubernetes manifest validation

Status: pending.

```text
Pending CI verification run
```

## Notes

Fill this document only with output from commands that actually ran. If a step was skipped, leave it pending and say why.
