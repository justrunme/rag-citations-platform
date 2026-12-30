---
id: k8s-admission-kyverno-opa
title: Kyverno and OPA admission policy for cluster guardrails
source_url: https://docs.platform.example/security/k8s-admission-kyverno-opa
updated_at: "2026-04-10"
owner: security-platform
access: public
acl: ["public"]
---

# Kyverno and OPA admission policy for cluster guardrails

Admission controllers run after authentication and authorization and before objects are persisted. Validating policies reject unsafe manifests. Mutating policies can add defaults. Kyverno and OPA Gatekeeper are common policy engines for those checks.

## Validation failure policy

A validating webhook or policy engine must fail closed in production. If the webhook times out or the policy Pods are down, `failurePolicy: Fail` rejects the request. `failurePolicy: Ignore` admits objects when the guardrail is unavailable, which is a bypass. Exclude only the namespaces required to recover the policy engine itself, and keep that exclusion list short.

Kyverno ClusterPolicy rules can require labels, forbid privileged containers, and check image registries. OPA Gatekeeper uses ConstraintTemplates written in Rego and Constraints that bind those templates to kinds and namespaces.

## Mutation, dry-run, and audit

Mutating policies should be idempotent. A second admission pass must not keep changing the object. Start new rules in audit or dry-run mode, measure violations, then switch to enforce. A policy that suddenly blocks a platform upgrade needs a documented exception path with an expiry.

Do not encode secret values in policy. Check that a Secret reference exists, not that the Secret contains a particular token. After a policy deploy, create a known-good and a known-bad fixture in a staging namespace and confirm admit versus deny.
