"""Validation of configuration changes made while the server is running."""

import logging
from typing import Any

from pydantic import ValidationError

from dicom_py_mock_server.config import AppConfig

_PORTS = ("port", "scp_port", "hl7_port", "auto_push_port")
_NOT_NEGATIVE = ("mwl_rate_per_hr", "auto_push_sec")
_AT_LEAST_ONE = ("mwl_window_hr", "min_slices", "max_slices")


def _range_error(name: str, value: Any) -> str | None:
    if name in _PORTS and not 1 <= value <= 65535:
        return "must be between 1 and 65535"
    if name in _NOT_NEGATIVE and value < 0:
        return "must not be negative"
    if name in _AT_LEAST_ONE and value < 1:
        return "must be at least 1"
    if name == "max_slices" and value > 1024:
        return "must be at most 1024"
    if name == "log_level" and not isinstance(getattr(logging, value.upper(), None), int):
        return "is not a log level"
    if name in ("storage_dir", "received_dir") and not value.strip():
        return "must not be empty"
    return None


def validate_changes(current: AppConfig, changes: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Return the changes converted to their setting types, and a message for each invalid one."""
    candidate = current.model_copy()
    valid: dict[str, Any] = {}
    errors: list[str] = []
    for name, value in changes.items():
        try:
            AppConfig.__pydantic_validator__.validate_assignment(candidate, name, value)
        except ValidationError as exc:
            errors.append(f"{name}: {exc.errors()[0]['msg']}")
            continue
        converted = getattr(candidate, name)
        if problem := _range_error(name, converted):
            errors.append(f"{name}: {problem}")
        else:
            valid[name] = converted

    slices = ("min_slices", "max_slices")
    if not errors and set(slices) & set(valid) and candidate.min_slices > candidate.max_slices:
        errors.append("min_slices must not be greater than max_slices")
    return valid, errors
