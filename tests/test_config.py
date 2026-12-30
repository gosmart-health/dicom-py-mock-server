"""Unit tests for configuration loading, env variables, and .env file reading."""

from dicom_py_mock_server.config import AppConfig


def test_default_config_values():
    """Test default values when no environment variables are set."""
    cfg = AppConfig(_env_file=None)
    assert cfg.scp_ae_title == "GOSMART_MOCK"
    assert cfg.ae_title == "GOSMART_MOCK"
    assert cfg.scp_port == 11114
    assert cfg.log_path == "./logs"
    assert cfg.log_file.endswith("dicom_mock_server.log")
    assert cfg.log_rotation_days == 7
    assert cfg.templates_path == "./templates"
    assert cfg.mwl_window_hr == 24
    assert cfg.mwl_rate_per_hr == 12.0
    assert cfg.min_slices == 8
    assert cfg.max_slices == 24
    assert cfg.patient_suffix == "_GSH"
    assert cfg.pn_suffix == "_GSH"
    assert cfg.institution_name == "GO SMART CLINIC"
    assert cfg.id_prefix == "GSH-"
    assert cfg.transfer_syntax == "JPEG2000_LOSSLESS"
    assert cfg.stress is False
    assert cfg.auto_push_ae == ""
    assert cfg.auto_push_host == "127.0.0.1"
    assert cfg.auto_push_port == 11113
    assert cfg.auto_push_sec == 0.0
    assert cfg.fhir_patient_id_system == "urn:oid:2.16.840.1.113883.4.3.25"


def test_env_variables_override(monkeypatch):
    """Test overriding config via environment variables."""
    monkeypatch.setenv("GOSMART_MS_SCP_AE_TITLE", "CUSTOM_AE")
    monkeypatch.setenv("GOSMART_MS_SCP_PORT", "12345")
    monkeypatch.setenv("GOSMART_MS_LOG_PATH", "/custom/log/path")
    monkeypatch.setenv("GOSMART_MS_LOG_ROTATION_DAYS", "14")
    monkeypatch.setenv("GOSMART_TEMPLATES_PATH", "/custom/templates")
    monkeypatch.setenv("GOSMART_MS_MWL_WINDOW_HR", "48")
    monkeypatch.setenv("GOSMART_MS_MWL_RATE_PER_HR", "20")
    monkeypatch.setenv("GOSMART_MS_MIN_SLICES", "16")
    monkeypatch.setenv("GOSMART_MS_MAX_SLICES", "32")
    monkeypatch.setenv("GOSMART_MS_PATIENT_SUFFIX", "_TEST")
    monkeypatch.setenv("GOSMART_MS_PN_SUFFIX", "_PHY")
    monkeypatch.setenv("GORMART_MS_INSTITUTION_NAME", "MY CLINIC")
    monkeypatch.setenv("GOSMART_MS_ID_PREFIX", "TEST-")
    monkeypatch.setenv("GOSMART_MS_AUTO_PUSH_AE", "AUTO_DEST_AE")
    monkeypatch.setenv("GOSMART_MS_AUTO_PUSH_HOST", "192.168.1.100")
    monkeypatch.setenv("GOSMART_MS_AUTO_PUSH_PORT", "11114")
    monkeypatch.setenv("GOSMART_MS_AUTO_PUSH_SEC", "15")

    cfg = AppConfig()
    assert cfg.scp_ae_title == "CUSTOM_AE"
    assert cfg.ae_title == "CUSTOM_AE"
    assert cfg.scp_port == 12345
    assert cfg.log_path == "/custom/log/path"
    assert cfg.log_rotation_days == 14
    assert cfg.templates_path == "/custom/templates"
    assert cfg.mwl_window_hr == 48
    assert cfg.mwl_rate_per_hr == 20.0
    assert cfg.min_slices == 16
    assert cfg.max_slices == 32
    assert cfg.patient_suffix == "_TEST"
    assert cfg.pn_suffix == "_PHY"
    assert cfg.institution_name == "MY CLINIC"
    assert cfg.id_prefix == "TEST-"
    assert cfg.auto_push_ae == "AUTO_DEST_AE"
    assert cfg.auto_push_host == "192.168.1.100"
    assert cfg.auto_push_port == 11114
    assert cfg.auto_push_sec == 15.0


def test_empty_string_env_variables_override(monkeypatch):
    """Test that empty strings are permitted for patient_suffix, pn_suffix, and id_prefix in env."""
    monkeypatch.setenv("GOSMART_MS_PATIENT_SUFFIX", "")
    monkeypatch.setenv("GOSMART_MS_PN_SUFFIX", "")
    monkeypatch.setenv("GOSMART_MS_ID_PREFIX", "")

    cfg = AppConfig()
    assert cfg.patient_suffix == ""
    assert cfg.pn_suffix == ""
    assert cfg.id_prefix == ""


def test_auto_push_env_aliases(monkeypatch):
    """Test overriding auto-push settings using alias env variables."""
    monkeypatch.setenv("AUTO_PUSH_AE", "ALIAS_DEST_AE")
    monkeypatch.setenv("AUTO_PUSH_HOST", "10.0.0.50")
    monkeypatch.setenv("AUTO_PUSH_PORT", "11115")
    monkeypatch.setenv("AUTO_PUSH_SEC", "30")

    cfg = AppConfig()
    assert cfg.auto_push_ae == "ALIAS_DEST_AE"
    assert cfg.auto_push_host == "10.0.0.50"
    assert cfg.auto_push_port == 11115
    assert cfg.auto_push_sec == 30.0


def test_env_file_reading(tmp_path, monkeypatch):
    """Test reading values from a .env file."""
    env_file = tmp_path / ".env"
    env_file.write_text(
        "GOSMART_MS_SCP_AE_TITLE=DOTENV_AE\n"
        "GOSMART_MS_SCP_PORT=22222\n"
        "GOSMART_MS_LOG_PATH=./dotenv_logs\n"
        "GOSMART_MS_LOG_ROTATION_DAYS=30\n"
        "GOSMART_TEMPLATES_PATH=./dotenv_templates\n"
        "GOSMART_MS_MWL_WINDOW_HR=12\n"
        "GOSMART_MS_MWL_RATE_PER_HR=6.5\n"
        "GOSMART_MS_MIN_SLICES=10\n"
        "GOSMART_MS_MAX_SLICES=40\n"
        "GOSMART_MS_PATIENT_SUFFIX=_DOTENV\n"
        "GOSMART_MS_PN_SUFFIX=_DOTENV_PN\n"
        "GORMART_MS_INSTITUTION_NAME=DOTENV CLINIC\n"
        "GOSMART_MS_ID_PREFIX=DOTENV-\n",
        encoding="utf-8",
    )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setitem(AppConfig.model_config, "env_file", ".env")
    cfg = AppConfig()

    assert cfg.scp_ae_title == "DOTENV_AE"
    assert cfg.scp_port == 22222
    assert cfg.log_path == "./dotenv_logs"
    assert cfg.log_rotation_days == 30
    assert cfg.templates_path == "./dotenv_templates"
    assert cfg.mwl_window_hr == 12
    assert cfg.mwl_rate_per_hr == 6.5
    assert cfg.min_slices == 10
    assert cfg.max_slices == 40
    assert cfg.patient_suffix == "_DOTENV"
    assert cfg.pn_suffix == "_DOTENV_PN"
    assert cfg.institution_name == "DOTENV CLINIC"
    assert cfg.id_prefix == "DOTENV-"


def test_fhir_plugin_and_generator_mode_defaults():
    """Test default values for FHIR plugin URL and generator mode."""
    cfg = AppConfig(_env_file=None)
    assert cfg.fhir_plugin_url == "http://localhost:8088"
    assert cfg.generator_mode == "internal"
    assert cfg.fhir_patient_count == 200


def test_fhir_plugin_and_generator_mode_aliases(monkeypatch):
    """Test aliases for generator mode and fhir plugin url."""
    monkeypatch.setenv("GOSMART_MS_WML_GENERATOR_MODE", "fhir")
    monkeypatch.setenv("GOSMART_MS_FHIR_PLUGIN_URL", "http://10.0.0.1:9099")
    monkeypatch.setenv("GOSMART_MS_FHIR_PATIENT_COUNT", "50")

    cfg = AppConfig()
    assert cfg.generator_mode == "fhir"
    assert cfg.fhir_plugin_url == "http://10.0.0.1:9099"
    assert cfg.fhir_patient_count == 50

    monkeypatch.delenv("GOSMART_MS_WML_GENERATOR_MODE")
    monkeypatch.delenv("GOSMART_MS_FHIR_PLUGIN_URL")
    monkeypatch.delenv("GOSMART_MS_FHIR_PATIENT_COUNT")
    monkeypatch.setenv("GENERATOR_MODE", "fhir_alt")
    monkeypatch.setenv("FHIR_PLUGIN_URL", "http://127.0.0.1:8080")
    monkeypatch.setenv("GOSMART_FHIR_PATIENT_COUNT", "75")
    cfg2 = AppConfig()
    assert cfg2.generator_mode == "fhir_alt"
    assert cfg2.fhir_plugin_url == "http://127.0.0.1:8080"
    assert cfg2.fhir_patient_count == 75


def test_fhir_patient_id_system_env_and_aliases(monkeypatch):
    """Test default, GOSMART_MS_FHIR_PATIENT_ID_SYSTEM, and FHIR_PATIENT_ID_SYSTEM aliases."""
    cfg_default = AppConfig(_env_file=None)
    assert cfg_default.fhir_patient_id_system == "urn:oid:2.16.840.1.113883.4.3.25"

    monkeypatch.setenv("GOSMART_MS_FHIR_PATIENT_ID_SYSTEM", "http://custom.hospital.org/mrn")
    cfg1 = AppConfig(_env_file=None)
    assert cfg1.fhir_patient_id_system == "http://custom.hospital.org/mrn"

    monkeypatch.delenv("GOSMART_MS_FHIR_PATIENT_ID_SYSTEM")
    monkeypatch.setenv("FHIR_PATIENT_ID_SYSTEM", "http://another.hospital.org/patid")
    cfg2 = AppConfig(_env_file=None)
    assert cfg2.fhir_patient_id_system == "http://another.hospital.org/patid"
