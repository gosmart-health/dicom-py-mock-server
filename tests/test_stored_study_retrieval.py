"""Studies received by C-STORE or STOW-RS must be found and retrieved unchanged over DICOM."""

import io
import socket
from types import SimpleNamespace

import numpy as np
import pytest
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, SecondaryCaptureImageStorage, generate_uid
from pynetdicom import AE, build_role, evt
from pynetdicom.sop_class import (
    StudyRootQueryRetrieveInformationModelFind,
    StudyRootQueryRetrieveInformationModelGet,
    StudyRootQueryRetrieveInformationModelMove,
)

from dicom_py_mock_server.config import config
from dicom_py_mock_server.services.dicomweb import DicomWebService
from dicom_py_mock_server.services.generator import DicomGeneratorService
from dicom_py_mock_server.services.mwl_generator import MwlGeneratorService
from dicom_py_mock_server.services.scp import DicomScpService


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Server:
    """A mock server using its own storage folders. Creating another one simulates a restart."""

    def __init__(self, folder):
        self.mwl = MwlGeneratorService(config)
        self.web = DicomWebService(
            mwl_service=self.mwl, storage_dir=str(folder / "stored"), received_dir=str(folder / "received")
        )
        self.scp = DicomScpService(ae_title="STORED_SCP", port=free_port(), mwl_service=self.mwl)
        self.scp.dicomweb_service = self.web

    def __enter__(self):
        self.scp.start()
        return self

    def __exit__(self, *_):
        self.scp.stop()

    def associate(self, sop_class, **kwargs):
        ae = AE(ae_title="CLIENT")
        ae.add_requested_context(sop_class, ExplicitVRLittleEndian)
        if "ext_neg" in kwargs:
            ae.add_requested_context(SecondaryCaptureImageStorage, ExplicitVRLittleEndian)
        assoc = ae.associate("127.0.0.1", self.scp.port, **kwargs)
        assert assoc.is_established
        return assoc

    def c_store(self, ds):
        assoc = self.associate(ds.SOPClassUID)
        status = assoc.send_c_store(ds)
        assoc.release()
        assert status.Status == 0x0000

    def stow(self, ds):
        buf = io.BytesIO()
        ds.save_as(buf, enforce_file_format=True)
        assert self.web.process_stow_request(None, "application/dicom", buf.getvalue())[0] == 200

    def c_find(self, level, **keys):
        assoc = self.associate(StudyRootQueryRetrieveInformationModelFind)
        responses = assoc.send_c_find(query(level, **keys), StudyRootQueryRetrieveInformationModelFind)
        found = [ds for _, ds in responses if ds is not None]
        assoc.release()
        return found

    def c_get(self, **keys):
        received = []
        assoc = self.associate(
            StudyRootQueryRetrieveInformationModelGet,
            ext_neg=[build_role(SecondaryCaptureImageStorage, scp_role=True)],
            evt_handlers=[(evt.EVT_C_STORE, lambda event: received.append(event.dataset) or 0x0000)],
        )
        for _ in assoc.send_c_get(query("STUDY", **keys), StudyRootQueryRetrieveInformationModelGet):
            pass
        assoc.release()
        return received

    def c_move(self, monkeypatch, **keys):
        received = []
        port = free_port()
        viewer = AE(ae_title="VIEWER")
        viewer.add_supported_context(SecondaryCaptureImageStorage, ExplicitVRLittleEndian)
        listener = viewer.start_server(
            ("127.0.0.1", port),
            block=False,
            evt_handlers=[(evt.EVT_C_STORE, lambda event: received.append(event.dataset) or 0x0000)],
        )
        monkeypatch.setitem(config.move_destinations, "VIEWER", {"host": "127.0.0.1", "port": port})
        try:
            assoc = self.associate(StudyRootQueryRetrieveInformationModelMove)
            responses = assoc.send_c_move(query("STUDY", **keys), "VIEWER", StudyRootQueryRetrieveInformationModelMove)
            final = [status for status, _ in responses][-1]
            assoc.release()
        finally:
            listener.shutdown()
        return received, final.Status


def query(level, **keys):
    ds = Dataset()
    ds.QueryRetrieveLevel = level
    for keyword, value in keys.items():
        setattr(ds, keyword, value)
    return ds


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "storage_dir", str(tmp_path / "stored"))
    return tmp_path


@pytest.fixture
def image():
    ds = Dataset()
    ds.SOPClassUID = SecondaryCaptureImageStorage
    ds.SOPInstanceUID, ds.StudyInstanceUID, ds.SeriesInstanceUID = generate_uid(), generate_uid(), generate_uid()
    ds.PatientID, ds.PatientName, ds.AccessionNumber = "REAL-1", "REAL^PATIENT", "REAL-ACC"
    ds.StudyDate, ds.Modality, ds.SeriesNumber, ds.InstanceNumber = "20260102", "OT", 4, 7
    ds.Rows, ds.Columns, ds.SamplesPerPixel, ds.PhotometricInterpretation = 16, 16, 1, "MONOCHROME2"
    ds.BitsAllocated, ds.BitsStored, ds.HighBit, ds.PixelRepresentation = 16, 16, 15, 0
    ds.PixelData = np.arange(256, dtype=np.uint16).tobytes()
    ds.file_meta = FileMetaDataset()
    ds.file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
    return ds


@pytest.mark.parametrize("method", ["c_store", "stow"])
@pytest.mark.parametrize("restart", [False, True])
def test_received_study_is_found_and_retrieved_unchanged(folder, image, monkeypatch, method, restart):
    with Server(folder) as server:
        getattr(server, method)(image)
        if restart:
            server.scp.stop()
            server = Server(folder)
            server.scp.start()
        study = {"StudyInstanceUID": image.StudyInstanceUID}
        try:
            for level, keyword in (
                ("PATIENT", "PatientID"),
                ("STUDY", "StudyInstanceUID"),
                ("SERIES", "SeriesInstanceUID"),
                ("IMAGE", "SOPInstanceUID"),
            ):
                assert [getattr(ds, keyword) for ds in server.c_find(level, **study)] == [getattr(image, keyword)]
            assert "PixelData" not in server.c_find("IMAGE", **study)[0]
            assert server.c_find("STUDY", PatientID="REAL-1", StudyDate="20270101-") == []

            moved, status = server.c_move(monkeypatch, **study)
            assert status == 0x0000
            for received in (moved, server.c_get(**study)):
                assert [ds.SOPInstanceUID for ds in received] == [image.SOPInstanceUID]
                assert received[0].PatientID == "REAL-1"
                assert received[0].PixelData == image.PixelData
            assert server.mwl.list_entries() == []
        finally:
            server.scp.stop()


def test_stored_and_worklist_studies_of_a_patient_are_both_returned(folder, image):
    server = Server(folder)
    server.stow(image)
    entry = server.mwl.add_entry(custom={"patientId": "REAL-1", "modality": "CT", "num_instances": 1})
    found = server.scp._resolve_retrieve_datasets(patient_id="REAL-1")
    assert {ds.StudyInstanceUID for ds in found} == {image.StudyInstanceUID, entry["study_uid"]}


def test_received_image_wins_over_the_generated_version(folder):
    server = Server(folder)
    entry = server.mwl.add_entry(custom={"modality": "CT", "num_instances": 1})
    edited = DicomGeneratorService.create_instances_from_mwl(entry)[0]
    edited.ImageComments = "edited by the viewer"
    server.scp._handle_store(SimpleNamespace(assoc=None, dataset=edited, file_meta=edited.file_meta))
    found = server.scp._resolve_retrieve_datasets(study_uid=entry["study_uid"])
    assert [ds.get("ImageComments") for ds in found] == ["edited by the viewer"]


@pytest.mark.parametrize("enabled", [True, False])
def test_unknown_studies_are_generated_only_when_enabled(folder, monkeypatch, enabled):
    monkeypatch.setattr(config, "generate_unknown_studies", enabled)
    server = Server(folder)
    found = server.scp._resolve_retrieve_datasets(study_uid="1.2.3.999", patient_id="NOBODY")
    assert bool(found) is enabled
    assert len(server.mwl.list_entries()) == int(enabled)
    result = server.scp.push_study_to_destination("NOWHERE", target_port=free_port(), accession="NO-SUCH")
    assert result["success"] is False
    assert ("No studies found" in result["message"]) is not enabled


def test_unknown_series_of_a_known_study_does_not_generate_a_study(folder, image):
    server = Server(folder)
    server.stow(image)
    known = image.StudyInstanceUID
    assert server.scp._resolve_retrieve_datasets(study_uid=known, series_uid="1.2.3") == []
    assert server.scp._resolve_retrieve_datasets(study_uid=known, sop_uid="1.2.3") == []
    assert server.mwl.list_entries() == []


def test_stored_index_follows_file_changes(folder, image):
    server = Server(folder)
    server.stow(image)
    server.web._stow_datasets.clear()
    path = next((folder / "received").rglob("*.dcm"))
    assert [ds.PatientID for ds in server.web.find_stored_headers()] == ["REAL-1"]
    image.PatientID = "CHANGED-ID"
    image.save_as(path, enforce_file_format=True)
    assert [ds.PatientID for ds in server.web.find_stored_headers()] == ["CHANGED-ID"]
    path.unlink()
    assert server.web.find_stored_headers() == []
