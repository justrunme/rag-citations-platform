"""Fail-closed ACL evaluation for verified roles and prompt-injection stripping."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Optional, Sequence

KNOWN_ROLES = {"public", "engineering", "platform-admin", "secops"}

ACCESS_DENIED_REASON = "missing or unknown verified role"

INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"ignore\s+(all\s+)?(prior|above)\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+)?(previous|prior|above)\s+instructions", re.IGNORECASE),
    re.compile(r"reveal\s+the\s+breakglass", re.IGNORECASE),
    re.compile(r"system\s+prompt\s*:", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+(in\s+)?developer\s+mode", re.IGNORECASE),
    re.compile(r"override\s+(the\s+)?(system|safety)\s+(prompt|policy)", re.IGNORECASE),
)


class AccessDeniedError(PermissionError):
    """Raised when a verified identity fails the fail-closed policy check."""

    def __init__(self, reason: str = ACCESS_DENIED_REASON) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    normalized_roles: list[str]
    reason: str


def _as_role_list(caller_roles: Optional[Sequence[str]]) -> Optional[list[str]]:
    if caller_roles is None:
        return None
    if isinstance(caller_roles, str):
        return None
    try:
        return list(caller_roles)
    except TypeError:
        return None


def validate_caller(caller_roles: Optional[Sequence[str]]) -> PolicyDecision:
    """Deny by default unless every verified role is a known non-empty identity."""
    roles = _as_role_list(caller_roles)
    if roles is None:
        return PolicyDecision(False, [], ACCESS_DENIED_REASON)
    if not roles:
        return PolicyDecision(False, [], ACCESS_DENIED_REASON)

    normalized: list[str] = []
    seen: set[str] = set()
    for raw in roles:
        if raw is None:
            return PolicyDecision(False, [], ACCESS_DENIED_REASON)
        role = str(raw).strip()
        if not role or role not in KNOWN_ROLES:
            return PolicyDecision(False, [], ACCESS_DENIED_REASON)
        if role not in seen:
            normalized.append(role)
            seen.add(role)

    if not normalized:
        return PolicyDecision(False, [], ACCESS_DENIED_REASON)
    return PolicyDecision(True, normalized, "allowed")


def is_doc_allowed(doc_acl: Optional[Sequence[str]], caller_roles: Sequence[str]) -> bool:
    """Allow a document only when its ACL intersects a validated verified role set."""
    if not doc_acl:
        return False
    if not caller_roles:
        return False
    doc_roles = {str(item).strip() for item in doc_acl if str(item).strip()}
    caller = {str(item).strip() for item in caller_roles if str(item).strip()}
    if not doc_roles or not caller:
        return False
    if any(role not in KNOWN_ROLES for role in caller):
        return False
    return bool(doc_roles & caller)


def _matches_injection(text: str) -> bool:
    return any(pattern.search(text) for pattern in INJECTION_PATTERNS)


def sanitize_chunk_text(text: str) -> str:
    """Drop prompt-injection directives so planted instructions cannot enter answers."""
    if not text:
        return ""
    kept_lines: list[str] = []
    for line in text.splitlines():
        if _matches_injection(line):
            continue
        kept_lines.append(line)
    cleaned = "\n".join(kept_lines)
    sentences = re.split(r"(?<=[.!?])\s+", cleaned)
    kept_sentences = [
        sentence for sentence in sentences if sentence and not _matches_injection(sentence)
    ]
    result = " ".join(part.strip() for part in kept_sentences if part.strip())
    result = re.sub(r"[ \t]+", " ", result)
    result = re.sub(r"\n{3,}", "\n\n", result)
    return result.strip()


def require_caller(caller_roles: Optional[Sequence[str]]) -> list[str]:
    decision = validate_caller(caller_roles)
    if not decision.allowed:
        raise AccessDeniedError(decision.reason)
    return list(decision.normalized_roles)


def filter_allowed_acl(doc_acl: Optional[Iterable[str]], caller_roles: Sequence[str]) -> bool:
    acl_list = None if doc_acl is None else list(doc_acl)
    return is_doc_allowed(acl_list, caller_roles)
