"""Every C-STORE association must leave an audit CSV file (REQ-FUN-021)."""

import csv
import re
import time
from types import SimpleNamespace

import numpy as np
import pytest
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, SecondaryCaptureImageStorage, generate_uid
from pynetdicom import AE, evt

from dicom_py_mock_server.config import config
from dicom_py_mock_server.services.csv_audit import CStoreAuditor
from tests.test_stored_study_retrieval import Server, free_port


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "storage_dir", str(tmp_path / "stored"))
    monkeypatch.setattr(config, "csv_path", str(tmp_path / "csv"))
    return tmp_path


def make_study(count: int = 2) -> list[Dataset]:
    study, series = generate_uid(), generate_uid()
    datasets = []
    for number in range(1, count + 1):
        ds = Dataset()
        ds.SOPClassUID, ds.SOPInstanceUID = SecondaryCaptureImageStorage, generate_uid()
        ds.StudyInstanceUID, ds.SeriesInstanceUID, ds.InstanceNumber = study, series, number
        ds.PatientID, ds.PatientName, ds.AccessionNumber, ds.Modality = "AUD-1", "AUDIT^ANNE", "AUD-ACC", "OT"
        ds.Rows, ds.Columns, ds.SamplesPerPixel, ds.PhotometricInterpretation = 16, 16, 1, "MONOCHROME2"
        ds.BitsAllocated, ds.BitsStored, ds.HighBit, ds.PixelRepresentation = 16, 16, 15, 0
        ds.PixelData = np.zeros(256, dtype=np.uint16).tobytes()
        ds.file_meta = FileMetaDataset()
        ds.file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
        datasets.append(ds)
    return datasets


def read_audits(folder, expected: int = 1) -> dict[str, list[dict[str, str]]]:
    """Wait for the expected number of files, because incoming audits are written when the connection closes."""
    deadline = time.monotonic() + 5
    while len(files := sorted((folder / "csv").glob("*.csv"))) < expected and time.monotonic() < deadline:
        time.sleep(0.02)
    assert len(files) == expected
    return {path.name: list(csv.DictReader(path.open(encoding="utf-8"))) for path in files}


def only_audit(folder) -> tuple[str, list[dict[str, str]]]:
    return next(iter(read_audits(folder).items()))


class Receiver:
    """A Storage SCP that answers with the given statuses in turn. None aborts the association."""

    def __init__(self, *statuses, required_title=None):
        self.port = free_port()
        self._statuses = list(statuses)
        self._ae = AE(ae_title="PACS")
        self._ae.require_called_aet = required_title is not None
        self._ae.ae_title = required_title or "PACS"
        self._ae.add_supported_context(SecondaryCaptureImageStorage, ExplicitVRLittleEndian)

    def _answer(self, event):
        status = self._statuses.pop(0) if self._statuses else 0x0000
        if status is None:
            event.assoc.abort()
            return 0x0110
        return status

    def __enter__(self):
        handlers = [(evt.EVT_C_STORE, self._answer)]
        self._server = self._ae.start_server(("127.0.0.1", self.port), block=False, evt_handlers=handlers)
        return self

    def __exit__(self, *_):
        self._server.shutdown()


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [
        ([0x0000, 0xB000], ["Accepted", "Accepted"]),
        ([0x0000, 0xA700], ["Accepted", "Rejected"]),
        ([0x0000, None], ["Accepted", "Dropped", "Dropped"]),
    ],
)
def test_push_is_audited_per_instance(folder, statuses, expected):
    study = make_study(len(expected))
    with Receiver(*statuses) as pacs:
        Server(folder).scp.push_datasets_to_destination(study, "PACS", target_port=pacs.port)

    name, rows = only_audit(folder)
    assert re.fullmatch(r"\d{14}_PACS\.csv", name)
    assert [row["Status"] for row in rows] == expected
    assert [row["Instance UID"] for row in rows] == [ds.SOPInstanceUID for ds in study]
    assert {row["Destination AE"] for row in rows} == {"PACS"}
    assert rows[0]["Patient Name"] == "AUDIT^ANNE"
    assert rows[0]["Patient ID"] == "AUD-1"
    assert rows[0]["Accession Number"] == "AUD-ACC"
    assert rows[0]["Study UID"] == study[0].StudyInstanceUID
    assert rows[0]["Series UID"] == study[0].SeriesInstanceUID
    assert re.fullmatch(r"\d{8}", rows[0]["Date"]) and re.fullmatch(r"\d{6}", rows[0]["Time"])
    assert float(rows[0]["Transfer Rate kb/s"]) > 0


def test_push_without_a_listener_is_audited_as_no_connection(folder):
    Server(folder).scp.push_datasets_to_destination(make_study(), "PACS", target_port=free_port())
    assert [row["Status"] for row in only_audit(folder)[1]] == ["No Connection", "No Connection"]


def test_push_to_a_refusing_receiver_is_audited_as_rejected(folder):
    with Receiver(required_title="OTHER") as pacs:
        Server(folder).scp.push_datasets_to_destination(make_study(), "PACS", target_port=pacs.port)
    assert [row["Status"] for row in only_audit(folder)[1]] == ["Rejected", "Rejected"]


def test_incoming_association_is_audited_once(folder, monkeypatch):
    study = make_study(3)
    with Server(folder) as server:
        assoc = server.associate(SecondaryCaptureImageStorage)
        assert [assoc.send_c_store(ds).Status for ds in study[:2]] == [0x0000, 0x0000]
        (folder / "file").write_text("x")
        monkeypatch.setattr(config, "storage_dir", str(folder / "file" / "sub"))
        assert assoc.send_c_store(study[2]).Status == 0x0110
        assoc.release()
        name, rows = only_audit(folder)
        assert server.scp._incoming_audits == {}

    assert name.endswith("_STORED_SCP.csv")
    assert [row["Status"] for row in rows] == ["Accepted", "Accepted", "Rejected"]
    assert [row["Instance UID"] for row in rows] == [ds.SOPInstanceUID for ds in study]


def test_queries_do_not_create_audit_files(folder):
    with Server(folder) as server:
        server.c_find("STUDY", PatientID="NOBODY")
    assert not (folder / "csv").exists()


def test_move_and_get_are_audited(folder, monkeypatch):
    study = make_study()
    with Server(folder) as server:
        for ds in study:
            server.stow(ds)
        server.c_move(monkeypatch, StudyInstanceUID=study[0].StudyInstanceUID)
        assert len(server.c_get(StudyInstanceUID=study[0].StudyInstanceUID)) == 2
        audits = read_audits(folder, expected=2)

    assert sorted(name.split("_", 1)[1] for name in audits) == ["CLIENT.csv", "VIEWER.csv"]
    for rows in audits.values():
        assert [row["Status"] for row in rows] == ["Accepted", "Accepted"]
        assert {row["Patient ID"] for row in rows} == {"AUD-1"}


def test_move_to_an_unreachable_destination_is_audited(folder, monkeypatch):
    study = make_study(1)
    monkeypatch.setitem(config.move_destinations, "GONE", {"host": "127.0.0.1", "port": free_port()})
    event = SimpleNamespace(
        move_destination="GONE",
        assoc=None,
        identifier=study[0],
        is_cancelled=False,
    )
    server = Server(folder)
    server.stow(study[0])
    steps = server.scp._handle_move(event)
    next(steps)  # Destination address. pynetdicom stops here when it cannot connect
    steps.close()
    assert [row["Status"] for row in only_audit(folder)[1]] == ["No Connection"]


def test_associations_in_the_same_second_get_separate_files(folder):
    study = make_study(1)
    auditors = [CStoreAuditor("PACS", study) for _ in range(3)]
    for auditor in auditors:
        auditor._session.start_time = auditors[0]._session.start_time
        auditor.finish()
        auditor.finish()  # A second call must not write again
    stem = auditors[0]._session.start_time.strftime("%Y%m%d%H%M%S")
    assert set(read_audits(folder, 3)) == {f"{stem}_PACS.csv", f"{stem}_PACS_2.csv", f"{stem}_PACS_3.csv"}


def test_peer_controlled_title_cannot_escape_the_folder(folder):
    CStoreAuditor("../../EVIL", make_study(1)).finish()
    assert only_audit(folder)[0].endswith("_.._.._EVIL.csv")


@pytest.mark.parametrize("kind", ["disabled", "unwritable"])
def test_transfers_work_without_an_audit_folder(folder, monkeypatch, kind):
    (folder / "blocker").write_text("x")
    monkeypatch.setattr(config, "csv_path", "" if kind == "disabled" else str(folder / "blocker" / "csv"))
    with Receiver() as pacs:
        result = Server(folder).scp.push_datasets_to_destination(make_study(), "PACS", target_port=pacs.port)
    assert result["success"] is True
    assert list(folder.rglob("*.csv")) == []
