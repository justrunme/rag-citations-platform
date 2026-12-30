---
id: k8s-hpa-autoscaling
title: HorizontalPodAutoscaler scaling on CPU and custom metrics
source_url: https://docs.platform.example/cluster/k8s-hpa-autoscaling
updated_at: "2026-04-05"
owner: platform-sre
access: public
acl: ["public"]
---

# HorizontalPodAutoscaler scaling on CPU and custom metrics

A HorizontalPodAutoscaler (HPA) changes the replica count of a Deployment, StatefulSet, or other scale subresource. It does not add nodes. Cluster autoscaler or Karpenter must provide capacity when Pending Pods appear.

## targetCPUUtilizationPercentage and resource metrics

The metrics server must be installed for CPU and memory HPAs. `targetCPUUtilizationPercentage` compares average usage to the Pod CPU request. If the request is missing, the HPA cannot compute utilization and scaling stalls.

```yaml
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: web-hpa
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: web
  minReplicas: 3
  maxReplicas: 20
  metrics:
    - type: Resource
      resource:
        name: cpu
        target:
          type: Utilization
          averageUtilization: 70
```

Keep `minReplicas` high enough for disruption budgets. An HPA that can scale to one replica will fight a PodDisruptionBudget that requires two available Pods.

## Custom metrics and behavior

Custom and external metrics need an adapter such as Prometheus Adapter. Queue depth, request concurrency, and inference `num_requests_waiting` are typical signals. Scale on a metric that tracks user load, not on a metric that rises after the service is already saturated.

`behavior.scaleUp` and `behavior.scaleDown` set stabilization windows. Fast scale-up with slow scale-down avoids flapping. After a deploy, confirm the HPA reports current metrics and that replica changes stay inside `maxReplicas`.
