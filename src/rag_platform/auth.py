"""OIDC-style JWT verification against a JWKS with fail-closed error handling."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

import jwt
from jwt import PyJWK

from rag_platform.policy import KNOWN_ROLES, AccessDeniedError, require_caller

ALLOWED_ALGORITHMS = ("RS256", "HS256")
DEFAULT_ROLES_CLAIM = "roles"
JWKS_FETCH_TIMEOUT_SECONDS = 5.0


class AuthError(Exception):
    """Raised when a bearer token cannot be accepted. Callers return zero chunks."""

    def __init__(self, message: str, status_code: int = 401) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.chunk_count = 0


@dataclass(frozen=True)
class Principal:
    subject: str
    roles: list[str]
    claims: dict[str, Any]


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def _load_jwks_file(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AuthError("unable to load JWKS from {}".format(path), 401) from exc
    if not isinstance(payload, dict):
        raise AuthError("JWKS document must be a JSON object", 401)
    return payload


def _load_jwks_url(url: str) -> dict[str, Any]:
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=JWKS_FETCH_TIMEOUT_SECONDS) as response:
            raw = response.read()
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise AuthError("unable to fetch JWKS from {}".format(url), 401) from exc
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AuthError("JWKS URL did not return valid JSON", 401) from exc
    if not isinstance(payload, dict):
        raise AuthError("JWKS document must be a JSON object", 401)
    return payload


def load_jwks(
    jwks: Optional[Mapping[str, Any]] = None,
    jwks_url: Optional[str] = None,
    jwks_path: Optional[str] = None,
) -> dict[str, Any]:
    """Load a JWKS document from an explicit dict, URL, or local JSON file."""
    if jwks is not None:
        if not isinstance(jwks, Mapping):
            raise AuthError("explicit JWKS must be a mapping", 401)
        return dict(jwks)
    url = (jwks_url if jwks_url is not None else _env("RAG_JWKS_URL")).strip()
    path = (jwks_path if jwks_path is not None else _env("RAG_JWKS_PATH")).strip()
    if path:
        return _load_jwks_file(Path(path))
    if url:
        return _load_jwks_url(url)
    raise AuthError("JWKS is not configured", 401)


def _jwks_keys(document: Mapping[str, Any]) -> list[dict[str, Any]]:
    keys = document.get("keys")
    if not isinstance(keys, list) or not keys:
        raise AuthError("JWKS does not contain signing keys", 401)
    parsed: list[dict[str, Any]] = []
    for item in keys:
        if isinstance(item, dict):
            parsed.append(item)
    if not parsed:
        raise AuthError("JWKS does not contain signing keys", 401)
    return parsed


def _select_jwk(
    keys: Sequence[Mapping[str, Any]],
    kid: Optional[str],
    alg: str,
) -> Mapping[str, Any]:
    candidates: list[Mapping[str, Any]] = []
    for key in keys:
        key_alg = str(key.get("alg") or "").strip()
        if key_alg and key_alg != alg:
            continue
        kty = str(key.get("kty") or "")
        if alg == "RS256" and kty != "RSA":
            continue
        if alg == "HS256" and kty != "oct":
            continue
        candidates.append(key)
    if kid:
        matched = [key for key in candidates if str(key.get("kid") or "") == kid]
        if len(matched) == 1:
            return matched[0]
        if not matched:
            raise AuthError("JWT kid does not match a JWKS key", 401)
        raise AuthError("JWT kid matches more than one JWKS key", 401)
    if len(candidates) == 1:
        return candidates[0]
    raise AuthError("unable to select a JWKS key for this token", 401)


def _normalize_roles(raw: object) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        value = raw.strip()
        return [value] if value else []
    if isinstance(raw, (list, tuple)):
        roles: list[str] = []
        for item in raw:
            if item is None:
                continue
            role = str(item).strip()
            if role:
                roles.append(role)
        return roles
    return []


class Authenticator:
    """Verify RS256 and HS256 JWTs and extract the subject plus roles claim."""

    def __init__(
        self,
        jwks: Mapping[str, Any],
        issuer: str,
        audience: str,
        roles_claim: str = DEFAULT_ROLES_CLAIM,
    ) -> None:
        if not issuer.strip() or not audience.strip():
            raise AuthError("JWT issuer and audience must be configured", 401)
        self.jwks = dict(jwks)
        self.issuer = issuer.strip()
        self.audience = audience.strip()
        self.roles_claim = roles_claim.strip() or DEFAULT_ROLES_CLAIM
        self._keys = _jwks_keys(self.jwks)

    @classmethod
    def from_env(
        cls,
        jwks: Optional[Mapping[str, Any]] = None,
        issuer: Optional[str] = None,
        audience: Optional[str] = None,
        roles_claim: Optional[str] = None,
    ) -> "Authenticator":
        loaded = load_jwks(jwks=jwks)
        resolved_issuer = (issuer if issuer is not None else _env("RAG_JWT_ISSUER")).strip()
        resolved_audience = (audience if audience is not None else _env("RAG_JWT_AUDIENCE")).strip()
        resolved_claim = (
            roles_claim
            if roles_claim is not None
            else (_env("RAG_JWT_ROLES_CLAIM") or DEFAULT_ROLES_CLAIM)
        )
        if not resolved_issuer or not resolved_audience:
            raise AuthError("RAG_JWT_ISSUER and RAG_JWT_AUDIENCE must be set", 401)
        return cls(
            jwks=loaded,
            issuer=resolved_issuer,
            audience=resolved_audience,
            roles_claim=resolved_claim,
        )

    def verify(self, token: str) -> Principal:
        if token is None or not str(token).strip():
            raise AuthError("missing bearer token", 401)
        compact = str(token).strip()
        try:
            header = jwt.get_unverified_header(compact)
        except jwt.exceptions.PyJWTError as exc:
            raise AuthError("malformed bearer token", 401) from exc
        alg = str(header.get("alg") or "")
        if alg not in ALLOWED_ALGORITHMS:
            raise AuthError("unsupported JWT algorithm", 401)
        kid_raw = header.get("kid")
        kid = str(kid_raw) if kid_raw is not None and str(kid_raw).strip() else None
        jwk_dict = _select_jwk(self._keys, kid, alg)
        try:
            signing_key = PyJWK.from_dict(dict(jwk_dict)).key
        except (jwt.exceptions.PyJWTError, ValueError, TypeError) as exc:
            raise AuthError("JWKS key could not be parsed", 401) from exc
        try:
            claims = jwt.decode(
                compact,
                key=signing_key,
                algorithms=[alg],
                issuer=self.issuer,
                audience=self.audience,
                options={"require": ["exp", "iss", "aud", "sub"]},
            )
        except jwt.ExpiredSignatureError as exc:
            raise AuthError("bearer token is expired", 401) from exc
        except jwt.InvalidAudienceError as exc:
            raise AuthError("bearer token audience is invalid", 401) from exc
        except jwt.InvalidIssuerError as exc:
            raise AuthError("bearer token issuer is invalid", 401) from exc
        except jwt.InvalidSignatureError as exc:
            raise AuthError("bearer token signature is invalid", 401) from exc
        except jwt.exceptions.PyJWTError as exc:
            raise AuthError("bearer token is invalid", 401) from exc
        if not isinstance(claims, dict):
            raise AuthError("bearer token claims are invalid", 401)
        subject = str(claims.get("sub") or "").strip()
        if not subject:
            raise AuthError("bearer token is missing sub", 401)
        roles = _normalize_roles(claims.get(self.roles_claim))
        return Principal(subject=subject, roles=roles, claims=dict(claims))


_AUTHENTICATOR: Optional[Authenticator] = None


def reset_authenticator() -> None:
    global _AUTHENTICATOR
    _AUTHENTICATOR = None


def configure_authenticator(authenticator: Authenticator) -> Authenticator:
    global _AUTHENTICATOR
    _AUTHENTICATOR = authenticator
    return authenticator


def get_authenticator() -> Authenticator:
    global _AUTHENTICATOR
    if _AUTHENTICATOR is None:
        _AUTHENTICATOR = Authenticator.from_env()
    return _AUTHENTICATOR


def parse_bearer_header(authorization: Optional[str]) -> str:
    if authorization is None or not authorization.strip():
        raise AuthError("missing Authorization header", 401)
    parts = authorization.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise AuthError("Authorization header must be a Bearer token", 401)
    return parts[1].strip()


def authenticate_token(token: Optional[str]) -> Principal:
    principal = get_authenticator().verify("" if token is None else token)
    try:
        verified_roles = require_caller(principal.roles)
    except AccessDeniedError as exc:
        raise AuthError("missing or unknown verified role", 403) from exc
    if any(role not in KNOWN_ROLES for role in verified_roles):
        raise AuthError("missing or unknown verified role", 403)
    return Principal(subject=principal.subject, roles=verified_roles, claims=principal.claims)


def authenticate_authorization_header(authorization: Optional[str]) -> Principal:
    return authenticate_token(parse_bearer_header(authorization))
