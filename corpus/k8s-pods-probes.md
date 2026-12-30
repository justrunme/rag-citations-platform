---
id: k8s-pods-probes
title: Kubernetes Pod lifecycle and container probes
source_url: https://docs.platform.example/cluster/k8s-pods-probes
updated_at: "2026-04-02"
owner: platform-sre
access: public
acl: ["public"]
---

# Kubernetes Pod lifecycle and container probes

A Pod is the smallest schedulable unit in Kubernetes. Probe configuration decides when a container is considered started, ready for traffic, and healthy enough to keep running.

## Pod phases and restart policy

A Pod moves through Pending, Running, Succeeded, Failed, and Unknown. The kubelet applies `restartPolicy` when a container exits. Deployments and StatefulSets require `restartPolicy: Always`. A Job usually uses `OnFailure` or `Never`. CrashLoopBackOff is not a phase. It is the kubelet backoff delay after repeated container failures.

Init containers run to completion before app containers start. Sidecar containers that must stay up for the Pod lifetime should use the native sidecar pattern with `restartPolicy: Always` on the sidecar, so Job Pods can still complete.

## startupProbe, livenessProbe, and readinessProbe

`startupProbe` protects slow-starting processes. While the startup probe is failing, the kubelet does not run liveness or readiness probes. Once the startup probe succeeds, it is disabled for that container.

`livenessProbe` decides whether the kubelet should restart the container. A failed liveness probe after `failureThreshold` kills the container. Use liveness only when a restart can recover the process. A deadlock that cannot be cleared by a restart should page a human instead of looping.

`readinessProbe` decides whether the Pod IP is published in Service endpoints. A failing readiness probe removes the Pod from load balancing and leaves the container running. Rolling updates wait for new Pods to become Ready before terminating old ones.

HTTP probes should hit a dedicated path such as `/healthz` for liveness and `/readyz` for readiness. `periodSeconds`, `timeoutSeconds`, `failureThreshold`, and `successThreshold` must match the process start time. A probe that times out under load will flap endpoints and restart healthy containers.

## Resource requests and probe timing

Set CPU and memory requests before tuning probes. A CPU-throttled container can miss probe deadlines even when the application is correct. After a deploy, confirm that new Pods pass startupProbe, become Ready, and only then receive Service traffic.
