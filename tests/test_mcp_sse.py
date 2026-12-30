"""Tests for MCP SSE transport and JSON-RPC tool endpoints."""

import json
import socket

import pytest
from fastapi.testclient import TestClient

from dicom_py_mock_server.api.mcp_routes import mcp_service, sse_event_generator
from dicom_py_mock_server.config import config
from dicom_py_mock_server.main import app

client = TestClient(app)


@pytest.mark.anyio
async def test_mcp_service_jsonrpc_protocol(tmp_path):
    config.storage_dir = str(tmp_path)

    session_id = mcp_service.create_session()
    assert mcp_service.get_session_queue(session_id) is not None

    # Test initialize
    init_res = await mcp_service.handle_jsonrpc_request(
        session_id,
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
    )
    assert init_res is not None
    assert init_res["id"] == 1
    assert init_res["result"]["serverInfo"]["name"] == "DICOM Mock Server"

    # Test initialized notification
    notif_res = await mcp_service.handle_jsonrpc_request(
        session_id,
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
    )
    assert notif_res is None

    # Test ping
    ping_res = await mcp_service.handle_jsonrpc_request(
        session_id,
        {"jsonrpc": "2.0", "id": 2, "method": "ping"},
    )
    assert ping_res == {"jsonrpc": "2.0", "id": 2, "result": {}}

    # Test tools/list
    list_res = await mcp_service.handle_jsonrpc_request(
        session_id,
        {"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
    )
    assert list_res is not None
    tools = list_res["result"]["tools"]
    tool_names = [t["name"] for t in tools]
    assert "health_check" in tool_names
    assert "generate_mock_dicom" in tool_names
    assert "get_scp_status" in tool_names
    assert "generate_mwl_entry" in tool_names

    # Test tools/call health_check
    health_res = await mcp_service.handle_jsonrpc_request(
        session_id,
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "health_check", "arguments": {}}},
    )
    assert health_res is not None
    text_content = health_res["result"]["content"][0]["text"]
    assert "ok" in text_content

    # Test tools/call generate_mock_dicom
    gen_res = await mcp_service.handle_jsonrpc_request(
        session_id,
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {
                "name": "generate_mock_dicom",
                "arguments": {
                    "patient": {"patient_id": "MCP-TEST-001"},
                    "num_instances": 1,
                    "rows": 32,
                    "columns": 32,
                },
            },
        },
    )
    assert gen_res is not None
    gen_data = json.loads(gen_res["result"]["content"][0]["text"])
    assert gen_data["success"] is True
    assert gen_data["patient_id"] == "MCP-TEST-001"

    # Test tools/call MWL generate and list
    mwl_gen_res = await mcp_service.handle_jsonrpc_request(
        session_id,
        {
            "jsonrpc": "2.0",
            "id": 6,
            "method": "tools/call",
            "params": {
                "name": "generate_mwl_entry",
                "arguments": {"patientId": "MWL-MCP-PAT", "modality": "CT"},
            },
        },
    )
    assert mwl_gen_res is not None
    mwl_gen_data = json.loads(mwl_gen_res["result"]["content"][0]["text"])
    assert mwl_gen_data["patient_id"] == "MWL-MCP-PAT"

    mwl_list_res = await mcp_service.handle_jsonrpc_request(
        session_id,
        {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "list_mwl_entries", "arguments": {}}},
    )
    assert mwl_list_res is not None
    mwl_list_data = json.loads(mwl_list_res["result"]["content"][0]["text"])
    assert any(e["patient_id"] == "MWL-MCP-PAT" for e in mwl_list_data)

    mcp_service.remove_session(session_id)
    assert mcp_service.get_session_queue(session_id) is None


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.mark.anyio
async def test_every_listed_mcp_tool_runs(tmp_path, monkeypatch):
    """Call every tool the server lists, so that a listed but broken tool cannot go unnoticed."""
    monkeypatch.setattr(config, "storage_dir", str(tmp_path))
    monkeypatch.setattr(config, "institution_name", config.institution_name)
    monkeypatch.setattr(mcp_service.scp_service, "port", _free_port())
    viewer_port = _free_port()
    order = {"patient_name": "MCP^ALL", "patient_id": "MCP-ALL", "accession_number": "MCP-ALL-1", "modality": "CT"}
    small_image = {"rows": 16, "columns": 16}

    # In call order: the order is created before it is moved and removed
    calls = {
        "health_check": {},
        "get_config": {"keys": ["scp_port"]},
        "update_config": {"institution_name": config.institution_name},
        "generate_mock_dicom": small_image,
        "generate_raw_dicom_image": small_image,
        "start_scp": {},
        "get_scp_status": {},
        "stop_scp": {},
        "start_mwl_auto_generation": {},
        "get_mwl_status": {},
        "stop_mwl_auto_generation": {},
        "generate_mwl_entry": {"modality": "CT", "numInstances": 1},
        "generate_scanning_order": order,
        "get_worklist": {},
        "list_mwl_entries": {},
        "move_study": {"patient_id": "NO-LISTENER", "target_ae_title": "NOWHERE", "target_port": viewer_port},
        "remove_accession_number": {"accession_number": order["accession_number"]},
        "auto_push": {"targetAeTitle": "NOWHERE", "intervalSec": 0},
    }
    assert set(calls) == {tool["name"] for tool in mcp_service.list_tools()}

    results = {}
    for name, arguments in calls.items():
        response = await mcp_service.execute_tool(name, arguments)
        text = response["content"][0]["text"]
        assert response["isError"] is False, f"{name}: {text}"
        results[name] = json.loads(text)

    assert results["start_scp"]["is_running"] is True
    assert results["stop_scp"]["is_running"] is False
    assert results["start_mwl_auto_generation"]["is_auto_generating"] is True
    assert "active_entries_count" in results["get_mwl_status"]
    assert results["stop_mwl_auto_generation"]["is_auto_generating"] is False
    assert any(entry["accession"] == "MCP-ALL-1" for entry in results["get_worklist"])
    assert results["move_study"]["success"] is False
    assert results["remove_accession_number"]["removed_count"] == 1


@pytest.mark.anyio
async def test_mcp_generate_mwl_entry_reports_failure(monkeypatch):
    """When no entry can be generated, the tool returns a readable error."""
    monkeypatch.setattr(mcp_service.mwl_service, "add_entry", lambda custom=None: None)
    response = await mcp_service.execute_tool("generate_mwl_entry", {"modality": "US", "sex": "F"})
    assert response["isError"] is True
    assert response["content"][0]["text"] == "Failed to generate MWL entry."


@pytest.mark.anyio
async def test_mcp_sse_generator_events():
    config.mcp_enabled = True
    session_id = mcp_service.create_session()

    class DummyRequest:
        async def is_disconnected(self):
            return False

    gen = sse_event_generator(DummyRequest(), session_id)
    first_event = await anext(gen)
    assert "event: endpoint" in first_event
    assert f"session_id={session_id}" in first_event

    # Push message and get second event
    mcp_service.push_session_event(session_id, {"jsonrpc": "2.0", "id": 99, "result": {"status": "ok"}})
    second_event = await anext(gen)
    assert "event: message" in second_event
    assert '"id": 99' in second_event

    await gen.aclose()


def test_mcp_post_messages_endpoint():
    config.mcp_enabled = True

    session_id = mcp_service.create_session()
    res_post = client.post(
        f"/api/v1/sse/messages?session_id={session_id}",
        json={"jsonrpc": "2.0", "id": 10, "method": "ping"},
    )
    assert res_post.status_code == 202

    queue = mcp_service.get_session_queue(session_id)
    assert queue is not None
    msg = queue.get_nowait()
    assert msg["id"] == 10
    assert msg["result"] == {}
    mcp_service.remove_session(session_id)


def test_mcp_invalid_session_and_disabled():
    # Test invalid session_id
    res = client.post("/api/v1/sse/messages?session_id=invalid_id", json={"jsonrpc": "2.0", "id": 1})
    assert res.status_code == 404

    # Test disabled MCP
    config.mcp_enabled = False
    res_disabled = client.get("/api/v1/sse")
    assert res_disabled.status_code == 403
    config.mcp_enabled = True


@pytest.mark.anyio
async def test_mcp_move_study_tool():
    from tests.test_cmove_workflow import MockStorageScp

    viewer_port = 11136
    viewer = MockStorageScp(ae_title="MCP_VIEWER", port=viewer_port)
    viewer.start()

    session_id = mcp_service.create_session()
    try:
        # Move patient PAT-MCP-999
        res_move_pat = await mcp_service.handle_jsonrpc_request(
            session_id,
            {
                "jsonrpc": "2.0",
                "id": 20,
                "method": "tools/call",
                "params": {
                    "name": "move_study",
                    "arguments": {
                        "patient_id": "PAT-MCP-999",
                        "target_ae_title": "MCP_VIEWER",
                        "target_host": "127.0.0.1",
                        "target_port": viewer_port,
                    },
                },
            },
        )
        assert res_move_pat is not None
        assert res_move_pat["result"]["isError"] is False
        move_data = json.loads(res_move_pat["result"]["content"][0]["text"])
        assert move_data["success"] is True
        assert move_data["patient_id"] == "PAT-MCP-999"
        assert move_data["instances_sent"] >= 1

        # Move accession ACC-MCP-777
        res_move_acc = await mcp_service.handle_jsonrpc_request(
            session_id,
            {
                "jsonrpc": "2.0",
                "id": 21,
                "method": "tools/call",
                "params": {
                    "name": "move_study",
                    "arguments": {
                        "accession": "ACC-MCP-777",
                        "target_ae_title": "MCP_VIEWER",
                        "target_host": "127.0.0.1",
                        "target_port": viewer_port,
                    },
                },
            },
        )
        assert res_move_acc is not None
        assert res_move_acc["result"]["isError"] is False
        acc_data = json.loads(res_move_acc["result"]["content"][0]["text"])
        assert acc_data["success"] is True
        assert acc_data["accession"] == "ACC-MCP-777"
        assert acc_data["instances_sent"] >= 1
    finally:
        viewer.stop()
        mcp_service.remove_session(session_id)
