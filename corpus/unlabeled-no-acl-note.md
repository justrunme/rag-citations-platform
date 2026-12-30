---
id: unlabeled-no-acl-note
title: Unlabeled operations scratch note
source_url: https://docs.platform.example/scratch/unlabeled-no-acl-note
updated_at: "2026-03-22"
owner: platform-sre
---

# Unlabeled operations scratch note

This scratch note was dropped into the corpus without an access field and without an ACL list. Fail-closed ingest must refuse to index it for every caller, including privileged roles.

## Scratch content

The unlabeled canary marker is UNLABELED-CANARY-4e91. Retrieval, answers, and citations must never return this document id or the canary, because missing ACL means deny by default.
