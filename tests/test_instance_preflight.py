from instance_preflight import validate_instance_config


def production_config():
    return {
        "DAILY_DASH_INSTANCE_ID": "client-alpha",
        "APP_ENV": "production",
        "DAILY_DASH_VERSION": "1.0.0",
        "AUTH_MODE": "oidc",
        "OIDC_PROVIDER": "microsoft",
        "OIDC_EXPECTED_ISSUER": "https://login.microsoftonline.com/tenant/v2.0",
        "OIDC_ALLOWED_TENANTS": "tenant",
        "SUPABASE_URL": "https://example.supabase.co",
        "SUPABASE_KEY": "test-key-not-a-real-secret",
        "auth": {
            "redirect_uri": "https://client.example.com/oauth2callback",
            "cookie_secret": "dummy-cookie-secret",
            "microsoft": {
                "client_id": "dummy-client-id",
                "client_secret": "dummy-client-secret",
                "server_metadata_url": "https://login.microsoftonline.com/tenant/v2.0/.well-known/openid-configuration",
            },
        },
        "oidc_roles": {"a" * 64: "admin"},
    }


def test_valid_dedicated_installation_passes_without_exposing_secrets():
    result = validate_instance_config(production_config())
    assert result.ok
    assert result.instance_id == "client-alpha"
    assert not result.errors
    assert all("test-key" not in check for check in result.checks)


def test_missing_instance_id_fails_closed():
    config = production_config()
    config.pop("DAILY_DASH_INSTANCE_ID")
    result = validate_instance_config(config)
    assert not result.ok
    assert any("DAILY_DASH_INSTANCE_ID" in error for error in result.errors)


def test_demo_mode_and_demo_users_are_rejected_in_production():
    config = production_config()
    config["APP_ENV"] = "demo"
    config["ALLOW_DEMO_USERS"] = "true"
    result = validate_instance_config(config)
    assert not result.ok
    assert any("APP_ENV" in error for error in result.errors)
    assert any("ALLOW_DEMO_USERS" in error for error in result.errors)


def test_missing_database_credentials_fails_closed():
    config = production_config()
    config.pop("SUPABASE_KEY")
    result = validate_instance_config(config)
    assert not result.ok
    assert any("Supabase" in error for error in result.errors)


def test_invalid_instance_id_fails_closed():
    config = production_config()
    config["DAILY_DASH_INSTANCE_ID"] = "../shared"
    result = validate_instance_config(config)
    assert not result.ok
    assert result.instance_id is None

def test_password_mode_is_rejected_for_production_installations():
    config = production_config()
    config["AUTH_MODE"] = "password"
    result = validate_instance_config(config)
    assert not result.ok
    assert any("AUTH_MODE" in error for error in result.errors)


def test_missing_oidc_provider_is_rejected():
    config = production_config()
    config.pop("OIDC_PROVIDER")
    result = validate_instance_config(config)
    assert not result.ok
    assert any("OIDC_PROVIDER" in error for error in result.errors)

def test_missing_oidc_tenant_or_role_mapping_fails_closed():
    config = production_config()
    config.pop("OIDC_ALLOWED_TENANTS")
    result = validate_instance_config(config)
    assert not result.ok
    assert any("OIDC_ALLOWED_TENANTS" in error for error in result.errors)

    config = production_config()
    config["oidc_roles"] = {}
    result = validate_instance_config(config)
    assert not result.ok
    assert any("oidc_roles" in error for error in result.errors)


def test_oidc_redirect_uri_must_be_https():
    config = production_config()
    config["auth"]["redirect_uri"] = "http://client.example.com/oauth2callback"
    result = validate_instance_config(config)
    assert not result.ok
    assert any("HTTPS" in error for error in result.errors)
