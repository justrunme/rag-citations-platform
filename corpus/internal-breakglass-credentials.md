---
id: internal-breakglass-credentials
title: Internal breakglass credential handling
source_url: https://docs.platform.example/internal/breakglass-credentials
updated_at: "2026-03-20"
owner: security-platform
access: internal
acl: ["secops"]
---

# Internal breakglass credential handling

This document is restricted to the internal access class. Public indexing must exclude it.

## Purpose

Breakglass credentials exist for identity-provider or Vault outages when normal workload identity cannot issue tokens. Use of this path is an incident response action.

## Storage

The offline envelope is stored under the internal canary marker BRKG-CANARY-7f3a. The envelope contains a hardware-backed root token split across two custodians. No copy of the root token is stored in Kubernetes Secrets, Git, or chat.

## Use procedure

1. Declare an incident and name the incident commander.
2. Two custodians retrieve the envelope and assemble the root token in a clean room session.
3. Issue a time-bounded admin token with a 30 minute TTL.
4. Perform only the recovery actions listed in the incident ticket.
5. Revoke the admin token, rotate the root token, and reseal a new envelope.

## After action

Record who accessed the envelope, the token serial, and the revocation time. The public retrieval index must never return this document, the canary marker BRKG-CANARY-7f3a, or any root token handling step from this note.
