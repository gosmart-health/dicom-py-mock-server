"""Settings, request options and SOP classes that used to be ignored (F-33 to F-35)."""

import pydicom
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from dicom_py_mock_server.api.mcp_routes import build_mcp_router, mcp_service
from dicom_py_mock_server.config import config
from dicom_py_mock_server.main import app

client = TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize("path", ["/api/v1/fhir_service_request", "/api/v1/fhir/Bundle", "/api/v1/fhir/ServiceRequest"])
def test_fhir_can_be_disabled(monkeypatch, path):
    monkeypatch.setattr(config, "fhir_enabled", False)

    assert client.post(path, json={"resourceType": "Bundle"}).status_code == 403

    monkeypatch.setattr(config, "fhir_enabled", True)
    assert client.post(path, json={"resourceType": "Bundle", "type": "message"}).status_code != 403


@pytest.mark.parametrize(("setting", "path"), [("/sse", "/sse"), ("custom/mcp/", "/custom/mcp")])
def test_mcp_sse_path_is_configurable(setting, path):
    paths = {route.path for route in build_mcp_router(setting).routes}

    assert paths == {path, f"{path}/messages", "/api/v1/sse", "/api/v1/sse/messages"}


def test_custom_mcp_path_accepts_messages():
    custom = FastAPI()
    custom.include_router(build_mcp_router("/mcp"))
    session_id = mcp_service.create_session()

    response = TestClient(custom).post(
        f"/mcp/messages?session_id={session_id}", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}
    )

    mcp_service.remove_session(session_id)
    assert response.status_code == 202


RAW = {"patient_id": "RAW-1", "patient_name": "Raw^One", "rows": 64, "columns": 64, "transfer_syntax": "RAW"}


def generate_raw(tmp_path, monkeypatch, **options):
    monkeypatch.setattr(config, "storage_dir", str(tmp_path))
    response = client.post("/api/v1/generate/raw", json={**RAW, **options})
    assert response.status_code == 200, response.text
    return pydicom.dcmread(response.json()["file_paths"][0])


def test_raw_image_number_is_used(tmp_path, monkeypatch):
    assert generate_raw(tmp_path, monkeypatch, image_number=7).InstanceNumber == 7


FULL = {"rows": 512, "columns": 512}


def test_raw_slice_overlay_option_is_used(tmp_path, monkeypatch):
    with_overlay = generate_raw(tmp_path, monkeypatch, image_number=3, include_slice_overlay=True, **FULL).pixel_array
    without = generate_raw(tmp_path, monkeypatch, image_number=3, include_slice_overlay=False, **FULL).pixel_array

    assert (with_overlay != without).any()


@pytest.mark.anyio
async def test_mcp_raw_image_number_is_used(tmp_path):
    result = await mcp_service.execute_tool(
        "generate_raw_dicom_image", {**RAW, "image_number": 5, "storage_dir": str(tmp_path)}
    )

    assert result["isError"] is False
    (path,) = tmp_path.glob("*.dcm")
    assert pydicom.dcmread(path).InstanceNumber == 5


@pytest.mark.parametrize(
    ("modality", "sop_class"),
    [
        ("CT", "CT Image Storage"),
        ("MR", "MR Image Storage"),
        ("US", "Ultrasound Image Storage"),
        ("CR", "Computed Radiography Image Storage"),
        ("OT", "Secondary Capture Image Storage"),
    ],
)
def test_generated_sop_class_matches_modality(tmp_path, monkeypatch, modality, sop_class):
    monkeypatch.setattr(config, "storage_dir", str(tmp_path))
    body = {"patient": {}, "study": {}, "series": {"modality": modality}, "rows": 64, "columns": 64}

    response = client.post("/api/v1/generate", json=body)

    ds = pydicom.dcmread(response.json()["file_paths"][0])
    assert ds.SOPClassUID.name == sop_class
    assert ds.file_meta.MediaStorageSOPClassUID == ds.SOPClassUID
