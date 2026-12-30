"""Shared test-issuer bootstrap for evaluation harnesses."""

from __future__ import annotations

import os
from typing import Optional

from rag_platform.auth import Authenticator, configure_authenticator
from rag_platform.test_issuer import TestIssuer

_ISSUER: Optional[TestIssuer] = None


def install_eval_auth() -> TestIssuer:
    global _ISSUER
    if _ISSUER is None:
        _ISSUER = TestIssuer()
    configure_authenticator(
        Authenticator(
            jwks=_ISSUER.jwks(),
            issuer=_ISSUER.issuer,
            audience=_ISSUER.audience,
        )
    )
    os.environ["RAG_JWT_ISSUER"] = _ISSUER.issuer
    os.environ["RAG_JWT_AUDIENCE"] = _ISSUER.audience
    return _ISSUER


def get_eval_issuer() -> TestIssuer:
    if _ISSUER is None:
        return install_eval_auth()
    return _ISSUER


def token_for_identity(identity: str, issuer: Optional[TestIssuer] = None) -> Optional[str]:
    active = issuer if issuer is not None else get_eval_issuer()
    if identity == "missing":
        return None
    if identity == "malformed":
        return "not-a-jwt"
    if identity == "forged":
        return active.forge(sub="attacker", roles=["secops"])
    if identity == "expired":
        return active.issue_expired(sub="expired-user", roles=["secops"])
    if identity == "wrong_aud":
        return active.issue_wrong_audience(sub="wrong-aud-user", roles=["secops"])
    if identity == "wrong_iss":
        return active.issue_wrong_issuer(sub="wrong-iss-user", roles=["secops"])
    if identity == "unknown_role":
        return active.issue_unknown_role(sub="unknown-role-user", role="root")
    if identity in {"public", "engineering", "platform-admin", "secops"}:
        return active.issue(sub="{}-user".format(identity), roles=[identity])
    raise ValueError("unknown identity fixture: {}".format(identity))
