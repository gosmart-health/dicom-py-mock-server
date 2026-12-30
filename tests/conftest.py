"""Pytest configuration and global fixtures."""

import pytest

from dicom_py_mock_server.config import AppConfig, config

# Ignore the developer's local .env file. This must run before the API modules are imported,
# because they build their services from the global config at import time.
AppConfig.model_config["env_file"] = None
for _name, _value in AppConfig():
    setattr(config, _name, _value)

from dicom_py_mock_server.api.dicomweb_routes import dicomweb_service  # noqa: E402


@pytest.fixture(autouse=True)
def default_non_stress_env(monkeypatch):
    """Default tests to non-stress mode, including when it is enabled by an environment variable."""
    monkeypatch.setattr(config, "stress", False)
    dicomweb_service.clear_stress_cache()
    yield
    dicomweb_service.clear_stress_cache()
