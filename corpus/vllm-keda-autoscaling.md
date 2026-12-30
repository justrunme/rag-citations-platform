---
id: vllm-keda-autoscaling
title: vLLM autoscaling with KEDA and waiting request metrics
source_url: https://docs.platform.example/ml/vllm-keda-autoscaling
updated_at: "2026-02-02"
owner: ml-platform
access: public
acl: ["public"]
---

# vLLM autoscaling with KEDA and waiting request metrics

vLLM serves generative models on GPU nodes. CPU utilization is a weak scale signal because a single replica can sit at low CPU while the GPU queue grows. Scale on inference queue depth instead.

## Metric: vllm:num_requests_waiting

vLLM exposes Prometheus metrics on the server. `vllm:num_requests_waiting` counts requests that have been accepted and are waiting for batch execution. A rising waiting count means current replicas cannot start new work promptly. `vllm:num_requests_running` counts requests already in a batch. Waiting is the better scale-out trigger. Running helps with dashboards and saturation analysis.

Scrape the metric per replica and sum or average it in the KEDA query. Average waiting requests per replica is easier to threshold than a raw sum when replica count changes.

## KEDA ScaledObject

A KEDA ScaledObject targets the vLLM Deployment or the serving custom resource. The Prometheus trigger queries `vllm:num_requests_waiting`. `threshold` is the average waiting requests that should trigger another replica. `minReplicaCount` and `maxReplicaCount` bound the range. GPU quota and Kueue admission still apply when new pods appear. KEDA cannot create GPUs that the cluster does not have.

```yaml
apiVersion: keda.sh/v1alpha1
kind: ScaledObject
metadata:
  name: vllm-serve
spec:
  scaleTargetRef:
    name: vllm-serve
  minReplicaCount: 1
  maxReplicaCount: 8
  cooldownPeriod: 300
  triggers:
    - type: prometheus
      metadata:
        serverAddress: http://prometheus.monitoring:9090
        metricName: vllm_num_requests_waiting
        query: avg(vllm:num_requests_waiting)
        threshold: "4"
```

Stabilization windows prevent flapping when waiting count oscillates around the threshold. Scale-down should be slower than scale-up. Dropping a replica unloads a large model and creates a new cold start later.

## Cold start and minReplicaCount

A vLLM replica cold start includes GPU scheduling, image pull if the node is empty, model weight load, and CUDA graph capture. That path often takes several minutes. If `minReplicaCount` is 0, the first request after idle waits through the full cold start. For interactive serving, keep `minReplicaCount` at 1 or higher so at least one warm replica remains.

Scale to zero only for batch or overnight endpoints that tolerate cold start. Document the expected cold start time next to the ScaledObject. Pair KEDA with a PodDisruptionBudget so node drain does not remove the last warm GPU replica.

## Failure modes

If Prometheus is down, KEDA cannot read the trigger. Configure fallback replica counts so the Deployment does not freeze at an unsafe size. If the metric name changes after a vLLM upgrade, the trigger reads empty data and scaling stops. Alert when the ScaledObject is not Ready.
