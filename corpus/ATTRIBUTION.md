# Corpus attribution

The Markdown documents in this directory are original technical notes written for this retrieval service. They describe common platform engineering practices around Kubernetes, admission control, certificate rotation, secret delivery, SLOs, GitOps, authorization, inference autoscaling, service mesh identity, backup restore drills, probes, NetworkPolicy, RBAC, autoscaling, storage, ingress, quotas, DNS, admission policy, and etcd recovery.

These notes are licensed under Apache-2.0, the same license as the rest of this repository. Copyright 2026 Andrey Lesnikov. The Kubernetes and platform engineering notes may also be reused under CC BY 4.0 with attribution to this repository.

These are original notes. Product and project names such as Kubernetes, Kueue, cert-manager, External Secrets Operator, Argo CD, vLLM, KEDA, Istio, Kanister, CoreDNS, Kyverno, OPA Gatekeeper, and etcd identify the systems under discussion.

Twenty-one notes carry `acl: ["public"]`. Two restricted notes carry document-level ACLs: `internal-breakglass-credentials` is limited to `secops`, and `internal-incident-draft` is limited to `platform-admin` and `secops`. A public sample note includes a planted prompt-injection sentence so answering can prove that instruction-like text is stripped. One scratch note has no ACL and no access field. Ingest must skip it. Restricted notes must not appear in retrieval results, answers, or citations for callers whose verified JWT roles do not intersect the document ACL.

`ATTRIBUTION.md` itself is not a retrieval document. The ingest path skips it because it has no YAML frontmatter block.
