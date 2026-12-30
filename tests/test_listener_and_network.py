"""Restarting the DICOM listener, and network settings (F-37, F-38)."""

import socket

import pytest
from fastapi.testclient import TestClient

from dicom_py_mock_server.api.routes import scp_service
from dicom_py_mock_server.config import AppConfig, config
from dicom_py_mock_server.main import app, cors_options
from dicom_py_mock_server.services.scp import DicomScpService

client = TestClient(app, raise_server_exceptions=False)


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture
def scp(monkeypatch):
    monkeypatch.setattr(config, "scp_host", "127.0.0.1")
    for name in ("auto_push_ae", "auto_push_host", "auto_push_port", "auto_push_sec"):
        monkeypatch.setattr(config, name, getattr(config, name))
    service = DicomScpService()
    service.port = free_port()
    yield service
    service.stop_auto_push()
    service.stop()


def start_auto_push(service):
    service.start_auto_push(target_ae_title="PEER", interval_sec=60, target_host="127.0.0.1", target_port=free_port())


def test_restarting_the_listener_resumes_auto_push(scp):
    scp.start()
    start_auto_push(scp)

    assert scp.stop().is_auto_pushing is False
    scp.stop()

    assert scp.start().is_auto_pushing is True


def test_auto_push_turned_off_while_stopped_stays_off(scp):
    scp.start()
    start_auto_push(scp)
    scp.stop()

    scp.stop_auto_push()

    assert scp.start().is_auto_pushing is False


def test_port_in_use_is_explained(monkeypatch):
    monkeypatch.setattr(config, "scp_host", "127.0.0.1")
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        monkeypatch.setattr(scp_service, "port", busy.getsockname()[1])
        monkeypatch.setattr(scp_service, "is_running", False)
        monkeypatch.setattr(scp_service, "server", None)

        response = client.post("/api/v1/scp/start")

    assert response.status_code == 409
    assert "GOSMART_MS_SCP_PORT" in response.json()["detail"]


@pytest.mark.parametrize(
    ("setting", "origins", "credentials"),
    [
        ("*", ["*"], False),
        ("http://a.test/, http://b.test", ["http://a.test", "http://b.test"], True),
        ("", [], True),
    ],
)
def test_cors_options(setting, origins, credentials):
    assert cors_options(setting) == {"allow_origins": origins, "allow_credentials": credentials}


def test_any_origin_is_allowed_without_credentials_by_default():
    response = client.get("/health", headers={"origin": "http://viewer.test"})

    assert response.headers["access-control-allow-origin"] == "*"
    assert "access-control-allow-credentials" not in response.headers


def test_listener_defaults(monkeypatch):
    for name in ("GOSMART_MS_SCP_HOST", "SCP_HOST", "GOSMART_MS_HL7_HOST", "HL7_HOST"):
        monkeypatch.delenv(name, raising=False)

    assert (AppConfig().scp_host, AppConfig().hl7_host) == ("0.0.0.0", "0.0.0.0")
