from oidc_auth import identity_digest, resolve_oidc_identity


def claims(**overrides):
    data = {
        "is_logged_in": True,
        "iss": "https://login.microsoftonline.com/tenant/v2.0",
        "sub": "subject-123",
        "iat": 1_000,
        "exp": 2_000,
        "tid": "tenant",
        "email": "person@example.com",
        "email_verified": True,
    }
    data.update(overrides)
    return data


def test_oidc_identity_uses_issuer_and_subject_and_explicit_role_mapping():
    digest = identity_digest(claims()["iss"], claims()["sub"])
    username, role, error = resolve_oidc_identity(
        claims(), {"oidc_roles": {digest: "admin"}}, now=1_500
    )
    assert username == f"oidc:{digest[:20]}"
    assert role == "admin"
    assert error is None


def test_email_is_not_an_authorization_identifier():
    first = identity_digest(claims()["iss"], claims()["sub"])
    changed_email = claims(email="attacker@example.com")
    assert identity_digest(changed_email["iss"], changed_email["sub"]) == first


def test_unmapped_subject_is_denied_even_when_email_looks_valid():
    username, role, error = resolve_oidc_identity(claims(), {}, now=1_500)
    assert username is None and role is None
    assert "non autorisée" in error


def test_expired_or_future_issued_token_is_denied():
    assert resolve_oidc_identity(claims(exp=1_000), {}, now=1_500)[1] is None
    assert resolve_oidc_identity(claims(iat=1_600), {}, now=1_500)[1] is None


def test_wrong_issuer_or_tenant_is_denied():
    assert resolve_oidc_identity(
        claims(), {"OIDC_EXPECTED_ISSUER": "https://wrong"}, now=1_500
    )[1] is None
    assert resolve_oidc_identity(
        claims(), {"OIDC_ALLOWED_TENANTS": "another"}, now=1_500
    )[1] is None


def test_unverified_email_is_denied_when_claim_is_present():
    assert resolve_oidc_identity(claims(email_verified=False), {}, now=1_500)[1] is None


def test_missing_subject_or_login_state_is_denied():
    assert resolve_oidc_identity(claims(sub=""), {}, now=1_500)[1] is None
    assert resolve_oidc_identity(claims(is_logged_in=False), {}, now=1_500)[1] is None

def test_not_before_and_client_audience_are_validated():
    assert resolve_oidc_identity(
        claims(nbf=1_600), {}, now=1_500
    )[1] is None
    secrets = {
        "auth": {"microsoft": {"client_id": "expected-client"}},
        "oidc_roles": {
            identity_digest(claims()["iss"], claims()["sub"]): "admin"
        },
    }
    assert resolve_oidc_identity(
        claims(aud="different-client"), secrets, now=1_500
    )[1] is None
    assert resolve_oidc_identity(
        claims(aud="expected-client"), secrets, now=1_500
    )[1] == "admin"
