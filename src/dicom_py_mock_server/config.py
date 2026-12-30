from pathlib import Path
from typing import Any

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppConfig(BaseSettings):
    """Global configuration settings for DICOM Mock Server."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="GOSMART_MS_",
        extra="ignore",
    )

    app_name: str = "DICOM Mock Server"
    app_version: str = "0.5.0"
    host: str = Field(
        default="127.0.0.1",
        validation_alias=AliasChoices("GOSMART_MS_HOST", "HOST"),
        description="HTTP host address",
    )
    port: int = Field(
        default=8000,
        validation_alias=AliasChoices("GOSMART_MS_PORT", "PORT"),
        description="HTTP port",
    )
    scp_ae_title: str = Field(
        default="GOSMART_MOCK",
        validation_alias=AliasChoices("GOSMART_MS_SCP_AE_TITLE", "GOSMART_MS_AE_TITLE", "SCP_AE_TITLE", "AE_TITLE"),
        description="Application Entity Title",
    )
    scp_port: int = Field(
        default=11114,
        validation_alias=AliasChoices("GOSMART_MS_SCP_PORT", "SCP_PORT"),
        description="DICOM SCP port",
    )
    storage_dir: str = Field(
        default="./data/dicom_storage",
        validation_alias=AliasChoices("GOSMART_MS_STORAGE_DIR", "STORAGE_DIR"),
        description="Path to store DICOM files",
    )
    received_dir: str = Field(
        default="./received",
        validation_alias=AliasChoices("GOSMART_MS_RECEIVED_DIR", "RECEIVED_DIR"),
        description="Path to store received STOW-RS DICOM files",
    )
    csv_path: str = Field(
        default="./csv",
        validation_alias=AliasChoices("GOSMART_MS_CSV_PATH", "GORMART_MS_CSV_PATH", "CSV_PATH"),
        description="Path to store C-STORE audit CSV logs",
    )
    stow_duplicate_handling: str = Field(
        default="accept",
        validation_alias=AliasChoices("GOSMART_MS_STOW_DUPLICATE_HANDLING", "STOW_DUPLICATE_HANDLING"),
        description="STOW-RS duplicate instance handling policy: 'accept', 'warn', or 'reject'",
    )
    log_level: str = Field(
        default="INFO",
        validation_alias=AliasChoices("GOSMART_MS_LOG_LEVEL", "LOG_LEVEL"),
        description="Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL)",
    )
    log_path: str = Field(
        default="./logs",
        validation_alias=AliasChoices("GOSMART_MS_LOG_PATH", "GOSMART_MS_LOG_FILE", "LOG_PATH", "LOG_FILE"),
        description="Directory or file path for log files",
    )
    log_rotation_days: int = Field(
        default=7,
        validation_alias=AliasChoices("GOSMART_MS_LOG_ROTATION_DAYS", "LOG_ROTATION_DAYS"),
        description="Log auto-rotation interval in days",
    )
    log_backup_count: int = Field(
        default=4,
        validation_alias=AliasChoices("GOSMART_MS_LOG_BACKUP_COUNT", "LOG_BACKUP_COUNT"),
        description="Number of backup log files to retain",
    )
    log_json_format: bool = Field(
        default=True,
        validation_alias=AliasChoices("GOSMART_MS_LOG_JSON_FORMAT", "LOG_JSON_FORMAT"),
        description="Enable JSON log formatting for log files",
    )
    templates_path: str = Field(
        default="./templates",
        validation_alias=AliasChoices("GOSMART_TEMPLATES_PATH", "GOSMART_MS_TEMPLATES_PATH", "TEMPLATES_PATH"),
        description="Path to templates directory",
    )
    mwl_window_hr: int = Field(
        default=24,
        validation_alias=AliasChoices("GOSMART_MS_MWL_WINDOW_HR", "MWL_WINDOW_HR"),
        description="MWL active retention window in hours",
    )
    mwl_rate_per_hr: float = Field(
        default=12.0,
        validation_alias=AliasChoices("GOSMART_MS_MWL_RATE_PER_HR", "MWL_RATE_PER_HR"),
        description="Creation rate of new MWL entries per hour during business hours (9am-5pm)",
    )
    mcp_enabled: bool = Field(
        default=True,
        validation_alias=AliasChoices("GOSMART_MS_MCP_ENABLED", "MCP_ENABLED"),
        description="Enable MCP SSE integration endpoints",
    )
    mcp_sse_path: str = Field(
        default="/sse",
        validation_alias=AliasChoices("GOSMART_MS_MCP_SSE_PATH", "MCP_SSE_PATH"),
        description="Base path for MCP SSE endpoint",
    )
    min_slices: int = Field(
        default=8,
        validation_alias=AliasChoices("GOSMART_MS_MIN_SLICES", "MIN_SLICES"),
        description="Minimum number of slices for volume image generation",
    )
    max_slices: int = Field(
        default=24,
        validation_alias=AliasChoices("GOSMART_MS_MAX_SLICES", "MAX_SLICES"),
        description="Maximum number of slices for volume image generation",
    )
    transfer_syntax: str = Field(
        default="JPEG2000_LOSSLESS",
        validation_alias=AliasChoices("GOSMART_MS_TRANSFER_SYNTAX", "TRANSFER_SYNTAX"),
        description="Default DICOM Transfer Syntax for generated images (RAW, JPEG, JPEG2000, JPEG2000_LOSSLESS, RLE)",
    )
    stress: bool = Field(
        default=False,
        validation_alias=AliasChoices("GOSMART_MS_STRESS", "STRESS"),
        description=(
            "Enable high-performance stress mode (single frame compression, demographics overlay only, no slice number)"
        ),
    )
    synthetic_mode: bool = Field(
        default=False,
        validation_alias=AliasChoices("GOSMART_MS_SYNTHETIC_MODE", "SYNTHETIC_MODE"),
        description="Enable synthetic slice rotation mode (rotates template slices to match min/max slice limits)",
    )
    move_destinations: dict[str, dict[str, Any]] = Field(
        default_factory=dict,
        validation_alias=AliasChoices("GOSMART_MS_MOVE_DESTINATIONS", "MOVE_DESTINATIONS"),
        description="Mapping of Move Destination AE Titles to target host and port dicts",
    )
    generate_unknown_studies: bool = Field(
        default=True,
        validation_alias=AliasChoices("GOSMART_MS_GENERATE_UNKNOWN_STUDIES", "GENERATE_UNKNOWN_STUDIES"),
        description=(
            "Generate a mock study when C-MOVE, C-GET, or a REST/MCP move requests a study that does not exist. "
            "When disabled, such requests match nothing"
        ),
    )
    auto_push_ae: str = Field(
        default="",
        validation_alias=AliasChoices("GOSMART_MS_AUTO_PUSH_AE", "AUTO_PUSH_AE"),
        description="Target AE title for auto-push of generated studies; default empty string and normally disabled",
    )
    auto_push_host: str = Field(
        default="127.0.0.1",
        validation_alias=AliasChoices("GOSMART_MS_AUTO_PUSH_HOST", "AUTO_PUSH_HOST"),
        description="Target host / IP for auto-push of generated studies",
    )
    auto_push_port: int = Field(
        default=11113,
        validation_alias=AliasChoices("GOSMART_MS_AUTO_PUSH_PORT", "AUTO_PUSH_PORT"),
        description="Target port for auto-push of generated studies",
    )
    auto_push_sec: float = Field(
        default=0.0,
        validation_alias=AliasChoices("GOSMART_MS_AUTO_PUSH_SEC", "AUTO_PUSH_SEC"),
        description="Auto-push interval in seconds; default or 0 will not push",
    )
    patient_suffix: str = Field(
        default="_GSH",
        validation_alias=AliasChoices("GOSMART_MS_PATIENT_SUFFIX", "PATIENT_SUFFIX"),
        description="Suffix appended to patient last name to avoid PACS collisions",
    )
    pn_suffix: str = Field(
        default="_GSH",
        validation_alias=AliasChoices("GOSMART_MS_PN_SUFFIX", "PN_SUFFIX"),
        description="Suffix appended to generated physician names to avoid PACS collisions",
    )
    institution_name: str = Field(
        default="GO SMART CLINIC",
        validation_alias=AliasChoices(
            "GOSMART_MS_INSTITUTION_NAME",
            "GORMART_MS_INSTITUTION_NAME",
            "INSTITUTION_NAME",
        ),
        description="Default Institution Name attribute for generated DICOM studies and MWL entries",
    )
    id_prefix: str = Field(
        default="GSH-",
        validation_alias=AliasChoices("GOSMART_MS_ID_PREFIX", "ID_PREFIX"),
        description="Prefix prepended to patient ID and accession number to avoid PACS collisions",
    )
    dicom_namespace_uuid: str = Field(
        default="6ba7b810-9dad-11d1-80b4-00c04fd430c8",
        validation_alias=AliasChoices("GOSMART_MS_NAMESPACE_UUID", "GOSMART_MS_DICOM_NAMESPACE_UUID", "NAMESPACE_UUID"),
        description="Persistent UUID namespace used for deterministic ITU-T X.667 DICOM UID generation",
    )
    dicom_uid_version: int = Field(
        default=5,
        validation_alias=AliasChoices("GOSMART_MS_UID_VERSION", "GOSMART_MS_DICOM_UID_VERSION", "UID_VERSION"),
        description="UUID version for deterministic DICOM UID generation (5 for SHA-1, 3 for MD5)",
    )
    hl7_enabled: bool = Field(
        default=True,
        validation_alias=AliasChoices("GOSMART_MS_HL7_ENABLED", "HL7_ENABLED"),
        description="Enable HL7 v2 MLLP socket listener",
    )
    scp_host: str = Field(
        default="0.0.0.0",
        validation_alias=AliasChoices("GOSMART_MS_SCP_HOST", "SCP_HOST"),
        description="DICOM SCP listener host address. All interfaces by default, so that other devices can connect",
    )
    cors_origins: str = Field(
        default="*",
        validation_alias=AliasChoices("GOSMART_MS_CORS_ORIGINS", "CORS_ORIGINS"),
        description="Comma-separated browser origins allowed to call the HTTP API, or * for any",
    )
    hl7_host: str = Field(
        default="0.0.0.0",
        validation_alias=AliasChoices("GOSMART_MS_HL7_HOST", "HL7_HOST"),
        description="HL7 v2 MLLP listener host address",
    )
    hl7_port: int = Field(
        default=2575,
        validation_alias=AliasChoices("GOSMART_MS_HL7_PORT", "HL7_PORT"),
        description="HL7 v2 MLLP listener TCP port",
    )
    hl7_app_name: str = Field(
        default="GOSMART_MWL",
        validation_alias=AliasChoices("GOSMART_MS_HL7_APP_NAME", "HL7_APP_NAME"),
        description="Receiving Application name for HL7 MSH and ACK segments",
    )
    hl7_facility: str = Field(
        default="GOSMART_HOSP",
        validation_alias=AliasChoices("GOSMART_MS_HL7_FACILITY", "HL7_FACILITY"),
        description="Receiving Facility name for HL7 MSH and ACK segments",
    )
    fhir_enabled: bool = Field(
        default=True,
        validation_alias=AliasChoices("GOSMART_MS_FHIR_ENABLED", "FHIR_ENABLED"),
        description="Enable FHIR ServiceRequest / Bundle REST endpoints",
    )
    fhir_plugin_url: str = Field(
        default="http://localhost:8088",
        validation_alias=AliasChoices("GOSMART_MS_FHIR_PLUGIN_URL", "FHIR_PLUGIN_URL"),
        description="FHIR Plugin Module URL. Always local.",
    )
    generator_mode: str = Field(
        default="internal",
        validation_alias=AliasChoices(
            "GOSMART_MS_WML_GENERATOR_MODE",
            "GOSMART_MS_MWL_GENERATOR_MODE",
            "GENERATOR_MODE",
            "WML_GENERATOR_MODE",
            "MWL_GENERATOR_MODE",
        ),
        description="Study generator mode 'internal', 'fhir', or empty, 'internal' as default",
    )
    fhir_patient_count: int = Field(
        default=200,
        validation_alias=AliasChoices(
            "GOSMART_MS_FHIR_PATIENT_COUNT",
            "GOSMART_FHIR_PATIENT_COUNT",
            "FHIR_PATIENT_COUNT",
        ),
        description="Patient imaging records to request per FHIR query",
    )
    fhir_patient_id_system: str = Field(
        default="urn:oid:2.16.840.1.113883.4.3.25",
        validation_alias=AliasChoices(
            "GOSMART_MS_FHIR_PATIENT_ID_SYSTEM",
            "FHIR_PATIENT_ID_SYSTEM",
        ),
        description="FHIR Patient identifier.system URI used to locate the primary patient ID (default Mass DL)",
    )

    @property
    def ae_title(self) -> str:
        return self.scp_ae_title

    @property
    def log_file(self) -> str:
        path = Path(self.log_path)
        if path.suffix == ".log" or path.is_file():
            return str(path)
        return str(path / "dicom_mock_server.log")


config = AppConfig()
