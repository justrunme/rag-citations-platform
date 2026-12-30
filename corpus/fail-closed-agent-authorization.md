---
id: fail-closed-agent-authorization
title: Fail-closed agent authorization and audit receipts
source_url: https://docs.platform.example/security/fail-closed-agent-authorization
updated_at: "2026-03-18"
owner: security-platform
access: public
acl: ["public"]
---

# Fail-closed agent authorization and audit receipts

Platform agents call cluster APIs, Git, and ticket systems on behalf of operators. Authorization for those calls must default-deny. A missing policy, a policy engine timeout, or an unknown action is a denial, not an allow.

## Default-deny policy checks

Every agent request carries an identity, an action, a resource, and a purpose. The policy engine evaluates those attributes against published rules. If no rule matches, the decision is deny. If the policy bundle fails to load, the decision is deny. If the engine does not answer within the deadline, the decision is deny.

Default-deny applies to tool selection as well as API verbs. An agent that can list pods cannot patch Deployments unless a write rule exists. Wildcard allow rules are forbidden in production policy. Break-glass elevation is a separate, time-bounded path with its own identity, and it is out of scope for this public note.

## Read-only audit versus write fail-closed

Read-only audit mode records the decision and the request attributes, then returns the data for allowed reads. Denied reads still produce an audit record. The caller receives an authorization error. Audit mode does not convert a deny into an allow.

Write operations fail closed. Create, update, patch, delete, apply, and exec require an explicit allow decision before the side effect runs. If the policy check errors, the write is not attempted. If the write succeeds, the agent records the result. If the write fails after an allow, the agent records the failure and does not retry with a broader permission set.

The split exists because a denied read leaks less than a mistaken write. Both paths still deny by default. Read-only audit is not a bypass.

## Receipts

Each decision emits a receipt: request id, caller identity, action, resource, policy version, decision, and timestamp. Write receipts also store the target resource version before and after the call when the API provides it. Receipts are append-only. Operators use them to answer who changed a Deployment and which policy version allowed the change.

Receipts must not contain secret values, tokens, or full environment dumps. Store a hash of the request body when the body may include sensitive fields. Retain receipts for the same window as cluster audit logs.

## Implementation checklist

Authenticate the agent with a short-lived workload identity. Authorize every tool invocation. Fail closed on policy errors for writes. Keep read-only audit enabled in every environment, including staging. Review deny spikes after policy deploys. A sudden drop in denies can mean a rule became too broad.
