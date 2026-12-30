"""Invalid MCP input, bad templates, changed folders and blocking work (F-29 to F-32)."""

import asyncio
import threading

import pytest
from fastapi.testclient import TestClient

from dicom_py_mock_server.api.dicomweb_routes import dicomweb_service
from dicom_py_mock_server.api.mcp_routes import mcp_service
from dicom_py_mock_server.config import AppConfig, config
from dicom_py_mock_server.main import app
from dicom_py_mock_server.services.mwl_generator import MwlGeneratorService

client = TestClient(app, raise_server_exceptions=False)


async def update(**settings):
    return await mcp_service.execute_tool("update_config", settings)


@pytest.mark.anyio
@pytest.mark.parametrize(
    "settings",
    [
        {"mwl_window_hr": "abc"},
        {"mwl_window_hr": 0},
        {"scp_port": 70000},
        {"auto_push_sec": -1},
        {"log_level": "LOUD"},
        {"min_slices": 30, "max_slices": 10},
        {"storage_dir": " "},
    ],
)
async def test_invalid_setting_changes_nothing(settings):
    before = mcp_service.config.model_dump()

    result = await update(**settings, institution_name="Changed")

    assert result["isError"] is True
    assert "Nothing was changed" in result["content"][0]["text"]
    assert mcp_service.config.model_dump() == before
    assert client.get("/api/v1/mwl/status").status_code == 200


@pytest.mark.anyio
async def test_valid_setting_is_converted(monkeypatch):
    monkeypatch.setattr(config, "mwl_window_hr", config.mwl_window_hr)

    result = await update(mwl_window_hr="12")

    assert result["isError"] is False
    assert config.mwl_window_hr == 12


@pytest.mark.anyio
async def test_changed_storage_folder_is_used_by_dicomweb(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "storage_dir", config.storage_dir)
    # Other tests pin the folder of the shared service
    monkeypatch.setattr(dicomweb_service, "_storage_dir", None)

    await update(storage_dir=str(tmp_path))

    assert dicomweb_service.storage_dir == tmp_path


def post(body):
    session_id = mcp_service.create_session()
    queue = mcp_service.get_session_queue(session_id)
    response = client.post(f"/api/v1/sse/messages?session_id={session_id}", json=body)
    reply = queue.get_nowait() if queue.qsize() else None
    mcp_service.remove_session(session_id)
    return response.status_code, reply


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ([{"jsonrpc": "2.0", "id": 1, "method": "ping"}], -32600),
        ("text", -32600),
        ({"jsonrpc": "2.0", "id": 1}, -32600),
        ({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": []}, -32602),
        ({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "x", "arguments": 3}}, -32602),
        ({"jsonrpc": "2.0", "id": 1, "method": "nope"}, -32601),
    ],
)
def test_bad_message_gets_a_json_rpc_error(body, code):
    status, reply = post(body)

    assert status == 202
    assert reply["error"]["code"] == code


def test_null_params_are_accepted():
    _, reply = post({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": None})

    assert reply["result"]["protocolVersion"]


@pytest.mark.parametrize(
    "body",
    [
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 1}},
        {"jsonrpc": "2.0", "id": 1, "result": {}},
    ],
)
def test_notifications_and_responses_get_no_reply(body):
    assert post(body) == (202, None)


def test_bad_template_files_are_skipped(tmp_path):
    series = tmp_path / "bad"
    series.mkdir()
    (series / "broken.json").write_text("{bad")
    (series / "list.json").write_text("[1]")
    (series / "good.json").write_text('{"modality": "XA"}')

    service = MwlGeneratorService(app_config=AppConfig(templates_path=str(tmp_path)))

    assert list(service.template_modalities) == ["XA"]


@pytest.mark.anyio
async def test_move_study_does_not_block_the_event_loop(monkeypatch):
    released = threading.Event()

    def slow_move(**kwargs):
        return {"success": released.wait(timeout=5)}

    monkeypatch.setattr(mcp_service.scp_service, "push_study_to_destination", slow_move)
    move = asyncio.create_task(mcp_service.execute_tool("move_study", {"accession": "A"}))
    await asyncio.sleep(0.05)
    released.set()

    assert '"success": true' in (await move)["content"][0]["text"]


def test_stow_does_not_run_on_the_event_loop(monkeypatch):
    on_loop = []

    def record(**kwargs):
        try:
            asyncio.get_running_loop()
            on_loop.append(True)
        except RuntimeError:
            on_loop.append(False)
        return 200, {}

    monkeypatch.setattr(dicomweb_service, "process_stow_request", record)

    client.post("/dicomweb/studies", content=b"x", headers={"content-type": "application/dicom"})
    client.post("/dicomweb/studies/1.2.3", content=b"x", headers={"content-type": "application/dicom"})

    assert on_loop == [False, False]
