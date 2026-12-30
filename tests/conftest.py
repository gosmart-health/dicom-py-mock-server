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
def default_test_env(monkeypatch, tmp_path_factory):
    """Default tests to non-stress mode, and keep C-STORE audit files out of the working directory."""
    monkeypatch.setattr(config, "stress", False)
    monkeypatch.setattr(config, "csv_path", str(tmp_path_factory.getbasetemp() / "csv"))
    dicomweb_service.clear_stress_cache()
    yield
    dicomweb_service.clear_stress_cache()
