"""Shared JWT fixtures for API and policy tests."""

from __future__ import annotations

import pytest
from eval.auth_fixture import get_eval_issuer, install_eval_auth

from rag_platform.test_issuer import TestIssuer


@pytest.fixture(scope="session", autouse=True)
def configured_auth() -> TestIssuer:
    return install_eval_auth()


@pytest.fixture(scope="session")
def issuer() -> TestIssuer:
    return get_eval_issuer()


@pytest.fixture
def public_token(issuer: TestIssuer) -> str:
    return issuer.issue(sub="public-user", roles=["public"])


@pytest.fixture
def secops_token(issuer: TestIssuer) -> str:
    return issuer.issue(sub="secops-user", roles=["secops"])


@pytest.fixture
def admin_token(issuer: TestIssuer) -> str:
    return issuer.issue(sub="admin-user", roles=["platform-admin"])


@pytest.fixture
def engineering_token(issuer: TestIssuer) -> str:
    return issuer.issue(sub="eng-user", roles=["engineering"])


def auth_header(token: str) -> dict[str, str]:
    return {"Authorization": "Bearer {}".format(token)}
