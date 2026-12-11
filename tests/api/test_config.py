from apps.api.app.config import Settings


def test_settings_are_typed_and_overridable() -> None:
    settings = Settings(_env_file=None, app_env="test", log_level="DEBUG")

    assert settings.app_env == "test"
    assert settings.log_level == "DEBUG"
    assert isinstance(settings.database_url, str)

