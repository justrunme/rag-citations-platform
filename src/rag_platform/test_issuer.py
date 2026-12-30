"""Local RSA-2048 OIDC test issuer for unit tests, quickstart, and CI."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any, Optional, Sequence

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

DEFAULT_TEST_ISSUER = "https://rag-citations.test/issuer"
DEFAULT_TEST_AUDIENCE = "rag-citations-platform"
DEFAULT_KID = "rag-test-rsa-1"
DEFAULT_TTL_SECONDS = 3600


class TestIssuer:
    """Ephemeral RSA issuer that publishes a JWKS and signs test JWTs."""

    __test__ = False

    def __init__(
        self,
        issuer: str = DEFAULT_TEST_ISSUER,
        audience: str = DEFAULT_TEST_AUDIENCE,
        kid: str = DEFAULT_KID,
    ) -> None:
        self.issuer = issuer
        self.audience = audience
        self.kid = kid
        self._private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self._public_key = self._private_key.public_key()
        self._forged_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def jwks(self) -> dict[str, Any]:
        jwk = json.loads(RSAAlgorithm.to_jwk(self._public_key))
        jwk["kid"] = self.kid
        jwk["use"] = "sig"
        jwk["alg"] = "RS256"
        return {"keys": [jwk]}

    def write_jwks(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.jwks(), indent=2) + "\n", encoding="utf-8")
        return path

    def issue(
        self,
        sub: str = "test-user",
        roles: Optional[Sequence[str]] = None,
        exp: Optional[int] = None,
        ttl_seconds: int = DEFAULT_TTL_SECONDS,
        iss: Optional[str] = None,
        aud: Optional[str] = None,
        extra_claims: Optional[dict[str, Any]] = None,
        algorithm: str = "RS256",
        signing_key: Any = None,
        kid: Optional[str] = None,
    ) -> str:
        now = int(time.time())
        payload: dict[str, Any] = {
            "sub": sub,
            "iss": self.issuer if iss is None else iss,
            "aud": self.audience if aud is None else aud,
            "iat": now,
            "exp": now + ttl_seconds if exp is None else int(exp),
            "roles": list(roles) if roles is not None else ["public"],
        }
        if extra_claims:
            payload.update(extra_claims)
        headers = {"kid": self.kid if kid is None else kid, "alg": algorithm, "typ": "JWT"}
        key = self._private_key if signing_key is None else signing_key
        token = jwt.encode(payload, key, algorithm=algorithm, headers=headers)
        return token if isinstance(token, str) else token.decode("utf-8")

    def issue_expired(self, sub: str = "test-user", roles: Optional[Sequence[str]] = None) -> str:
        return self.issue(sub=sub, roles=roles, exp=int(time.time()) - 30)

    def issue_wrong_audience(
        self,
        sub: str = "test-user",
        roles: Optional[Sequence[str]] = None,
        aud: str = "wrong-audience",
    ) -> str:
        return self.issue(sub=sub, roles=roles, aud=aud)

    def issue_wrong_issuer(
        self,
        sub: str = "test-user",
        roles: Optional[Sequence[str]] = None,
        iss: str = "https://evil.example/issuer",
    ) -> str:
        return self.issue(sub=sub, roles=roles, iss=iss)

    def issue_unknown_role(self, sub: str = "test-user", role: str = "root") -> str:
        return self.issue(sub=sub, roles=[role])

    def forge(
        self,
        sub: str = "attacker",
        roles: Optional[Sequence[str]] = None,
    ) -> str:
        return self.issue(
            sub=sub,
            roles=["secops"] if roles is None else roles,
            signing_key=self._forged_key,
        )

    def hs256_secret_jwk(self, secret: bytes, kid: str = "rag-test-hmac-1") -> dict[str, Any]:
        import base64

        encoded = base64.urlsafe_b64encode(secret).rstrip(b"=").decode("ascii")
        return {"kty": "oct", "k": encoded, "kid": kid, "alg": "HS256", "use": "sig"}

    def issue_hs256(
        self,
        secret: bytes,
        sub: str = "hmac-user",
        roles: Optional[Sequence[str]] = None,
        kid: str = "rag-test-hmac-1",
        ttl_seconds: int = DEFAULT_TTL_SECONDS,
    ) -> str:
        now = int(time.time())
        payload = {
            "sub": sub,
            "iss": self.issuer,
            "aud": self.audience,
            "iat": now,
            "exp": now + ttl_seconds,
            "roles": list(roles) if roles is not None else ["public"],
        }
        token = jwt.encode(payload, secret, algorithm="HS256", headers={"kid": kid, "typ": "JWT"})
        return token if isinstance(token, str) else token.decode("utf-8")


def write_issuer_bundle(
    output_dir: Path,
    roles: Sequence[str],
    sub: str = "local-user",
) -> dict[str, str]:
    issuer = TestIssuer()
    output_dir.mkdir(parents=True, exist_ok=True)
    jwks_path = issuer.write_jwks(output_dir / "jwks.json")
    token = issuer.issue(sub=sub, roles=list(roles))
    token_path = output_dir / "token.txt"
    token_path.write_text(token + "\n", encoding="utf-8")
    env_path = output_dir / "env.sh"
    env_path.write_text(
        "\n".join(
            [
                "export RAG_JWKS_PATH={}".format(jwks_path.resolve()),
                "export RAG_JWT_ISSUER={}".format(issuer.issuer),
                "export RAG_JWT_AUDIENCE={}".format(issuer.audience),
                "export RAG_BEARER_TOKEN={}".format(token),
                "",
            ]
        ),
        encoding="utf-8",
    )
    return {
        "jwks_path": str(jwks_path),
        "token_path": str(token_path),
        "token": token,
        "issuer": issuer.issuer,
        "audience": issuer.audience,
    }


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate a local RSA test JWKS and signed JWT")
    parser.add_argument(
        "--write-dir",
        default=".rag-test-issuer",
        help="Directory for JWKS and token",
    )
    parser.add_argument(
        "--roles",
        default="public",
        help="Comma-separated roles for the signed token",
    )
    parser.add_argument("--sub", default="local-user", help="JWT subject")
    return parser.parse_args(None if argv is None else list(argv))


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    roles = [part.strip() for part in str(args.roles).split(",") if part.strip()]
    bundle = write_issuer_bundle(Path(args.write_dir), roles=roles, sub=str(args.sub))
    print("jwks_path={}".format(bundle["jwks_path"]))
    print("token_path={}".format(bundle["token_path"]))
    print("issuer={}".format(bundle["issuer"]))
    print("audience={}".format(bundle["audience"]))
    print("token={}".format(bundle["token"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
