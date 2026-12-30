"""Tests for JWKS loading, RS256/HS256 verification, and fail-closed JWT errors."""

from __future__ import annotations

from rag_platform.auth import (
    Authenticator,
    AuthError,
    authenticate_authorization_header,
    authenticate_token,
    parse_bearer_header,
)
from rag_platform.test_issuer import TestIssuer


def test_rs256_token_extracts_subject_and_roles(issuer: TestIssuer) -> None:
    token = issuer.issue(sub="alice", roles=["public", "engineering"])
    principal = authenticate_token(token)
    assert principal.subject == "alice"
    assert principal.roles == ["public", "engineering"]


def test_hs256_token_verifies_against_oct_jwk(issuer: TestIssuer) -> None:
    secret = b"unit-test-hmac-secret-value-32bytes"
    jwk = issuer.hs256_secret_jwk(secret)
    authenticator = Authenticator(
        jwks={"keys": [jwk]},
        issuer=issuer.issuer,
        audience=issuer.audience,
    )
    token = issuer.issue_hs256(secret, sub="hmac-user", roles=["public"])
    principal = authenticator.verify(token)
    assert principal.subject == "hmac-user"
    assert principal.roles == ["public"]


def test_missing_malformed_forged_expired_and_wrong_claims_fail_closed(issuer: TestIssuer) -> None:
    with pytest_auth(401):
        authenticate_token(None)
    with pytest_auth(401):
        authenticate_token("not-a-jwt")
    with pytest_auth(401):
        authenticate_token(issuer.forge(roles=["secops"]))
    with pytest_auth(401):
        authenticate_token(issuer.issue_expired(roles=["public"]))
    with pytest_auth(401):
        authenticate_token(issuer.issue_wrong_audience(roles=["public"]))
    with pytest_auth(401):
        authenticate_token(issuer.issue_wrong_issuer(roles=["public"]))
    with pytest_auth(403):
        authenticate_token(issuer.issue_unknown_role())
    with pytest_auth(403):
        authenticate_token(issuer.issue(roles=[]))


def test_authorization_header_requires_bearer_scheme(issuer: TestIssuer) -> None:
    token = issuer.issue(roles=["public"])
    principal = authenticate_authorization_header("Bearer {}".format(token))
    assert principal.roles == ["public"]
    with pytest_auth(401):
        parse_bearer_header(None)
    with pytest_auth(401):
        parse_bearer_header("Basic abc")


class pytest_auth:
    def __init__(self, status_code: int) -> None:
        self.status_code = status_code

    def __enter__(self) -> "pytest_auth":
        return self

    def __exit__(self, exc_type: object, exc: object, _tb: object) -> bool:
        assert exc_type is AuthError
        assert isinstance(exc, AuthError)
        assert exc.status_code == self.status_code
        assert exc.chunk_count == 0
        return True
