from instance_preflight import validate_instance_config


def production_config():
    return {
        "DAILY_DASH_INSTANCE_ID": "client-alpha",
        "APP_ENV": "production",
        "DAILY_DASH_VERSION": "1.0.0",
        "SUPABASE_URL": "https://example.supabase.co",
        "SUPABASE_KEY": "test-key-not-a-real-secret",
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
