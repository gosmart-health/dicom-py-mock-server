"""Resent, changed and inactive orders (F-23, F-24, F-27)."""

import copy
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dicom_py_mock_server.api.routes import mwl_service
from dicom_py_mock_server.main import app

client = TestClient(app, raise_server_exceptions=False)
SYNTHEA_DIR = Path(__file__).parent / "synthea" / "fhir"


def hl7(order_control="NW", accession="RPT1", description="CT CHEST", control_id="M1", modality="CT"):
    return (
        f"MSH|^~\\&|A|B|C|D|20260101||ORM^O01|{control_id}|P|2.3\r"
        "PID|1||P9||DOE^JANE||19800101|F\r"
        f"ORC|{order_control}|{accession}\r"
        f"OBR|1|{accession}|{accession}|X^{description}|||||||||||||||{accession}|||||{modality}\r"
    )


def send_hl7(**kwargs):
    return client.post("/api/v1/hl7/simulate", content=hl7(**kwargs).encode(), headers={"content-type": "text/plain"})


def fhir_bundle(accession, status="active", description="CT Chest"):
    return {
        "resourceType": "Bundle",
        "type": "message",
        "entry": [
            {
                "fullUrl": "Patient/p",
                "resource": {
                    "resourceType": "Patient",
                    "id": "p",
                    "identifier": [{"value": "PF"}],
                    "name": [{"family": "Doe", "given": ["A"]}],
                    "gender": "male",
                    "birthDate": "1980-01-01",
                },
            },
            {
                "resource": {
                    "resourceType": "ServiceRequest",
                    "id": "s",
                    "status": status,
                    "intent": "order",
                    "subject": {"reference": "Patient/p"},
                    "identifier": [{"value": accession}],
                    "code": {"text": description},
                }
            },
        ],
    }


def send_fhir(accession, **kwargs):
    response = client.post("/api/v1/fhir_service_request", json=fhir_bundle(accession, **kwargs))
    assert response.status_code == 200, response.text
    return response.json()


def entries(accession):
    return [e for e in mwl_service.list_entries() if e["accession"] == accession]


@pytest.fixture(autouse=True)
def empty_worklist():
    mwl_service._entries.clear()
    yield
    mwl_service._entries.clear()


@pytest.mark.parametrize("order_control", ["NW", "XO"])
def test_hl7_resend_updates_the_entry(order_control):
    send_hl7(accession="RPT1")
    before = entries("RPT1")[0]

    response = send_hl7(order_control=order_control, accession="RPT1", description="CT HEAD", control_id="M2")

    assert response.status_code == 200
    assert "MSA|AA|M2" in response.text
    (after,) = entries("RPT1")
    assert after["study_description"] == "CT HEAD"
    assert after["study_uid"] == before["study_uid"]
    assert after["series_uid"] == before["series_uid"]
    assert after["num_instances"] == before["num_instances"]


def test_hl7_change_of_modality_replaces_the_images():
    send_hl7(accession="RPT2")
    study_uid = entries("RPT2")[0]["study_uid"]

    send_hl7(order_control="XO", accession="RPT2", modality="MR", description="MR BRAIN", control_id="M2")

    (after,) = entries("RPT2")
    assert after["modality"] == "MR"
    assert after["study_uid"] == study_uid


def test_other_accession_numbers_are_not_touched():
    send_hl7(accession="RPT3")
    send_hl7(accession="RPT4", control_id="M2")

    assert len(entries("RPT3")) == 1
    assert len(entries("RPT4")) == 1


def test_series_of_one_study_are_kept_apart():
    order = {"accession": "RPT5", "modality": "CT", "patient_id": "P1", "study_uid": "1.2.3"}
    for _ in range(2):
        mwl_service.add_entry(custom={**order, "series_uid": "1.2.3.1", "series_number": 1})
        mwl_service.add_entry(custom={**order, "series_uid": "1.2.3.2", "series_number": 2})

    assert sorted(e["series_uid"] for e in entries("RPT5")) == ["1.2.3.1", "1.2.3.2"]


def test_fhir_resend_updates_the_entry():
    send_fhir("FH1")
    study_uid = entries("FH1")[0]["study_uid"]

    send_fhir("FH1", description="CT Head")

    (after,) = entries("FH1")
    assert after["study_description"] == "CT Head"
    assert after["study_uid"] == study_uid


@pytest.mark.parametrize("status", ["draft", "on-hold", "completed", "unknown"])
def test_fhir_order_that_is_not_active_is_not_scheduled(status):
    result = send_fhir("FH2", status=status)

    assert result["status"] == "no_action"
    assert result["skipped"][0]["status"] == status
    assert entries("FH2") == []


@pytest.mark.parametrize(("status", "remaining"), [("on-hold", 0), ("completed", 0), ("draft", 1)])
def test_fhir_status_change_of_a_scheduled_order(status, remaining):
    send_fhir("FH3")
    other = copy.deepcopy(fhir_bundle("FH4"))
    client.post("/api/v1/fhir_service_request", json=other)

    send_fhir("FH3", status=status)

    assert len(entries("FH3")) == remaining
    assert len(entries("FH4")) == 1


def test_non_latin_control_id_gets_a_normal_response():
    response = send_hl7(accession="RPT6", control_id="日本")

    assert response.status_code == 200
    assert "MSA|AA|日本" in response.text
    assert response.headers["x-hl7-message-id"] == "%E6%97%A5%E6%9C%AC"
    assert len(entries("RPT6")) == 1


def test_loading_a_synthea_bundle_twice_keeps_one_entry_per_series():
    bundles = [json.loads(path.read_text()) for path in sorted(SYNTHEA_DIR.glob("*.json"))]
    client.post("/api/v1/synthea/load", json=bundles)
    first = sorted((e["accession"], e["series_uid"]) for e in mwl_service.list_entries())

    client.post("/api/v1/synthea/load", json=bundles)

    assert first
    assert sorted((e["accession"], e["series_uid"]) for e in mwl_service.list_entries()) == first
