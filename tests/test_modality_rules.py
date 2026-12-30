"""One set of modality rules for every order interface (F-21, F-22, F-25, F-26)."""

import pytest
from fastapi.testclient import TestClient

from dicom_py_mock_server.api.routes import mwl_service
from dicom_py_mock_server.main import app
from dicom_py_mock_server.services.mcp import McpService
from dicom_py_mock_server.services.modality import detect_modality, normalize_modality
from dicom_py_mock_server.services.synthea_utils import SyntheaUtils

client = TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def empty_worklist():
    mwl_service._entries.clear()
    yield
    mwl_service._entries.clear()


def rest(modality, sex="F", path="/api/v1/orders/scanning"):
    order = {"patient_name": "DOE^J", "patient_id": "P1", "accession_number": "MOD1", "modality": modality, "sex": sex}
    return client.post(path, json=order)


def hl7(modality="", description="CT CHEST", sex="F"):
    message = (
        "MSH|^~\\&|A|B|C|D|20260101||ORM^O01|M1|P|2.3\r"
        f"PID|1||P1||DOE^JANE||19800101|{sex}\r"
        "ORC|NW|MOD2\r"
        f"OBR|1|MOD2|MOD2|X^{description}|||||||||||||||MOD2|||||{modality}\r"
    )
    return client.post("/api/v1/hl7/simulate", content=message.encode(), headers={"content-type": "text/plain"})


def fhir(description, sex="female"):
    patient = {"resourceType": "Patient", "id": "p", "identifier": [{"value": "P1"}], "gender": sex}
    order = {
        "resourceType": "ServiceRequest",
        "status": "active",
        "intent": "order",
        "subject": {"reference": "Patient/p"},
        "identifier": [{"value": "MOD3"}],
        "code": {"text": description},
    }
    bundle = {"resourceType": "Bundle", "type": "message", "entry": [{"resource": patient}, {"resource": order}]}
    return client.post("/api/v1/fhir_service_request", json=bundle)


def modalities():
    return [e["modality"] for e in mwl_service.list_entries()]


@pytest.mark.parametrize("path", ["/api/v1/orders/scanning", "/api/v1/mwl/generate"])
def test_rest_refuses_a_modality_without_a_template(path):
    response = rest("XA", path=path)

    assert response.status_code == 422
    assert "No template images available for modality 'XA'" in response.json()["detail"]
    assert "Available: CR, CT, MR, US" in response.json()["detail"]
    assert modalities() == []


@pytest.mark.anyio
@pytest.mark.parametrize("tool", ["generate_scanning_order", "generate_mwl_entry"])
async def test_mcp_refuses_a_modality_without_a_template(tool):
    service = McpService(mwl_service=mwl_service)
    order = {"patient_name": "DOE^J", "patient_id": "P1", "accession_number": "MOD1", "modality": "XA"}

    result = await service.execute_tool(tool, order)

    assert result["isError"] is True
    assert "No template images available for modality 'XA'" in result["content"][0]["text"]
    assert modalities() == []


def test_internal_callers_get_no_substitute_images():
    assert mwl_service.add_entry(custom={"modality": "XA"}) is None


def test_male_ultrasound_order_says_why_through_every_interface():
    reasons = [
        rest("US", sex="M").json()["detail"],
        hl7(modality="US", sex="M").text,
        fhir("US Abdomen", sex="male").json()["detail"][0]["error"],
    ]

    assert all("No US template is usable for a patient of sex 'M'" in r for r in reasons)
    assert modalities() == []


@pytest.mark.parametrize(("description", "expected"), [("XR CHEST", "CR"), ("Chest X-ray", "CR"), ("MRI BRAIN", "MR")])
def test_description_gives_the_same_modality_in_hl7_and_fhir(description, expected):
    assert hl7(description=description).status_code == 200
    assert fhir(description).status_code == 200

    assert modalities() == [expected, expected]


def test_pet_is_reported_as_pt():
    assert "modality 'PT'" in hl7(description="PET SCAN").text
    assert "modality 'PT'" in fhir("PET scan").json()["detail"][0]["error"]


def test_order_without_a_recognizable_modality_is_refused():
    hl7_response = hl7(description="CHEST STUDY")
    fhir_response = fhir("Chest study")

    assert hl7_response.status_code == 422
    assert "Could not determine the modality" in hl7_response.text
    assert "Could not determine the modality" in fhir_response.json()["detail"][0]["error"]
    assert modalities() == []


@pytest.mark.parametrize(
    ("name", "available", "expected"),
    [("pet", [], "PT"), ("MRI", [], "MR"), ("XR", ["CR"], "CR"), ("XR", ["CR", "DX"], "DX"), (None, [], "")],
)
def test_normalize_modality(name, available, expected):
    assert normalize_modality(name, available) == expected


def test_detect_modality():
    assert detect_modality("CTA Chest") == "CT"
    assert detect_modality("MRCP") == "MR"
    assert detect_modality("Office visit") == ""


def test_synthea_loads_every_modality_that_has_a_template():
    assert SyntheaUtils(mwl_service=mwl_service).modalities == mwl_service.get_template_modalities()
    assert SyntheaUtils(mwl_service=mwl_service, modalities=["CT"]).modalities == ["CT"]
