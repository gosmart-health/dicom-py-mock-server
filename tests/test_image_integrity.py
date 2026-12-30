"""Requests must never change, shorten or mislabel the images that later requests receive."""

import io

import numpy as np
import pydicom
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, JPEG2000Lossless, JPEGBaseline8Bit, generate_uid
from pynetdicom.presentation import build_context

from dicom_py_mock_server.api.dicomweb_routes import dicomweb_service
from dicom_py_mock_server.api.routes import generator_service, mwl_service, scp_service
from dicom_py_mock_server.config import config
from dicom_py_mock_server.main import app
from dicom_py_mock_server.models.dicom import MockDicomRequest
from dicom_py_mock_server.services.generator import DicomGeneratorService, scale_to_8bit
from dicom_py_mock_server.services.scp import adapt_dataset_for_accepted_context

client = TestClient(app)
J2K = {"transferSyntax": str(JPEG2000Lossless)}


@pytest.fixture(autouse=True)
def isolated_storage(tmp_path, monkeypatch):
    """Give each test empty storage folders and caches."""
    monkeypatch.setattr(config, "storage_dir", str(tmp_path / "stored"))
    monkeypatch.setattr(dicomweb_service, "storage_dir", tmp_path / "stored")
    monkeypatch.setattr(dicomweb_service, "received_dir", tmp_path / "received")
    dicomweb_service.clear_cache(clear_stow=True)
    yield
    dicomweb_service.clear_cache(clear_stow=True)


def make_image(pixels: np.ndarray | None = None, study: str | None = None, series: str | None = None) -> Dataset:
    """Create an uncompressed image. Pixels of shape (..., 3) are RGB."""
    if pixels is None:
        pixels = np.arange(64 * 48, dtype=np.uint16).reshape(64, 48)
    is_color = pixels.dtype == np.uint8 and pixels.shape[-1] == 3
    ds = Dataset()
    ds.SOPClassUID = "1.2.840.10008.5.1.4.1.1.7"
    ds.SOPInstanceUID = generate_uid()
    ds.StudyInstanceUID = study or generate_uid()
    ds.SeriesInstanceUID = series or generate_uid()
    ds.Modality = "OT"
    ds.Rows, ds.Columns = pixels.shape[-3:-1] if is_color else pixels.shape[-2:]
    if pixels.ndim > (3 if is_color else 2):
        ds.NumberOfFrames = pixels.shape[0]
    ds.SamplesPerPixel = 3 if is_color else 1
    ds.PhotometricInterpretation = "RGB" if is_color else "MONOCHROME2"
    if is_color:
        ds.PlanarConfiguration = 0
    ds.BitsAllocated = ds.BitsStored = pixels.itemsize * 8
    ds.HighBit = ds.BitsStored - 1
    ds.PixelRepresentation = int(np.issubdtype(pixels.dtype, np.signedinteger))
    ds.PixelData = pixels.tobytes()
    ds.file_meta = FileMetaDataset()
    ds.file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
    return ds


def stow(*datasets: Dataset) -> None:
    for ds in datasets:
        buf = io.BytesIO()
        ds.save_as(buf, enforce_file_format=True)
        res = client.post("/dicomweb/studies", content=buf.getvalue(), headers={"Content-Type": "application/dicom"})
        assert res.status_code == 200


def study_url(uid: str) -> str:
    return f"/dicomweb/studies/{uid}"


def instance_url(ds: Dataset) -> str:
    return f"{study_url(ds.StudyInstanceUID)}/series/{ds.SeriesInstanceUID}/instances/{ds.SOPInstanceUID}"


def retrieve(ds: Dataset, **params: str) -> Dataset:
    res = client.get(instance_url(ds), params=params, headers={"Accept": "application/dicom"})
    assert res.status_code == 200
    return pydicom.dcmread(io.BytesIO(res.content))


def metadata_count(url: str, **params: int) -> int:
    res = client.get(f"{url}/metadata", params=params)
    return len(res.json()) if res.status_code == 200 else 0


def new_order(count: int = 6) -> dict:
    res = client.post("/api/v1/mwl/generate", json={"modality": "CT", "numInstances": count})
    assert res.status_code == 200
    return res.json()


# --- Limits and caching (F-06, F-07, F-14, F-15) ---


@pytest.mark.parametrize("first", [2, None])
def test_limit_does_not_affect_other_requests(first):
    url = study_url(new_order(6)["study_uid"])
    params = {"limit": first} if first else {}
    assert metadata_count(url, **params) == (first or 6)
    assert metadata_count(url) == 6
    assert metadata_count(url, limit=4) == 4


def test_limited_result_describes_the_whole_series():
    url = study_url(new_order(6)["study_uid"])
    limited = client.get(f"{url}/metadata", params={"limit": 2}).json()
    complete = client.get(f"{url}/metadata").json()
    assert limited == complete[:2]


def test_single_series_can_be_extended_without_changing_the_study():
    url = study_url(new_order(3)["study_uid"])
    assert metadata_count(url, slices=5) == 5
    assert metadata_count(url) == 3
    assert metadata_count(url, slices=5) == 5


def test_limit_applies_within_the_requested_series():
    study, series_a, series_b = generate_uid(), generate_uid(), generate_uid()
    stow(make_image(study=study, series=series_a), make_image(study=study, series=series_a))
    stow(make_image(study=study, series=series_b))
    for _ in range(2):  # First without, then with a cached study
        for series in (series_a, series_b):
            assert metadata_count(f"{study_url(study)}/series/{series}", limit=1) == 1
        assert metadata_count(study_url(study)) == 3


def test_instance_counts_are_bounded():
    url = study_url(new_order(1)["study_uid"])
    assert client.get(f"{url}/metadata", params={"limit": 1025}).status_code == 422
    assert client.post("/api/v1/mwl/generate", json={"modality": "CT", "numInstances": 1025}).status_code == 422


def test_deleted_order_is_not_served_from_cache():
    order = new_order(1)
    url = f"{study_url(order['study_uid'])}/metadata"
    assert client.get(url, params={"transferSyntax": "RAW"}).status_code == 200
    assert client.delete(f"/api/v1/mwl/{order['accession']}").status_code == 200
    assert client.get(url, params={"transferSyntax": "RAW"}).status_code == 404


def test_cache_notices_files_saved_by_cstore_and_generator():
    from types import SimpleNamespace

    first, second = make_image(), make_image()
    second.StudyInstanceUID = first.StudyInstanceUID
    for expected, ds in enumerate((first, second), start=1):
        event = SimpleNamespace(assoc=None, dataset=ds, file_meta=ds.file_meta)
        assert scp_service._handle_store(event) == 0x0000
        assert metadata_count(study_url(first.StudyInstanceUID)) == expected

    request = MockDicomRequest(rows=16, columns=16, study={"study_instance_uid": first.StudyInstanceUID})
    generator_service.generate_and_save(request, target_dir=config.storage_dir)
    assert metadata_count(study_url(first.StudyInstanceUID)) == 3


# --- Stored images are never modified (F-08, F-09) ---


def test_metadata_request_does_not_break_retrieval():
    ds = make_image()
    stow(ds)
    assert client.get(f"{study_url(ds.StudyInstanceUID)}/metadata", params=J2K).status_code == 200
    converted = retrieve(ds, **J2K)
    assert converted.file_meta.TransferSyntaxUID == JPEG2000Lossless
    assert np.array_equal(converted.pixel_array, ds.pixel_array)


def test_metadata_matches_the_converted_image():
    ds = make_image()
    stow(ds)
    url = f"{instance_url(ds)}/metadata"
    assert client.get(url, params={"transferSyntax": "JPEG"}).json()[0]["00280100"]["Value"] == [8]
    assert client.get(url).json()[0]["00280100"]["Value"] == [16]


@pytest.mark.parametrize("on_disk_only", [False, True])
def test_requests_in_any_format_leave_the_original_unchanged(on_disk_only):
    ds = make_image()
    stow(ds)
    if on_disk_only:
        dicomweb_service._stow_datasets.clear()
    for syntax in ("JPEG", "RLE", "JPEG2000_LOSSLESS", "JPEG2000_LOSSY"):
        retrieve(ds, transferSyntax=syntax)
        client.get(f"{study_url(ds.StudyInstanceUID)}/metadata", params={"transferSyntax": syntax})
        client.get(
            "/dicomweb/wado",
            params={
                "requestType": "WADO",
                "studyUID": ds.StudyInstanceUID,
                "seriesUID": ds.SeriesInstanceUID,
                "objectUID": ds.SOPInstanceUID,
                "transferSyntax": syntax,
            },
        )
    original = retrieve(ds)
    assert original.file_meta.TransferSyntaxUID == ExplicitVRLittleEndian
    assert original.PixelData == ds.PixelData


def test_sending_to_a_jpeg_only_peer_keeps_the_stored_image():
    ds = make_image()
    sent = adapt_dataset_for_accepted_context(ds, [build_context(ds.SOPClassUID, [JPEGBaseline8Bit])])
    assert sent.file_meta.TransferSyntaxUID == JPEGBaseline8Bit
    assert sent.BitsAllocated == 8
    assert ds.file_meta.TransferSyntaxUID == ExplicitVRLittleEndian
    assert ds.BitsAllocated == 16


# --- Color and bit depth (F-11, F-16) ---


def color_image(frames: int | None = None) -> Dataset:
    """Create a 64x48 image with a red top half and a blue bottom half."""
    pixels = np.zeros((64, 48, 3), dtype=np.uint8)
    pixels[:32, :, 0] = 200
    pixels[32:, :, 2] = 120
    return make_image(np.stack([pixels] * frames) if frames else pixels)


@pytest.mark.parametrize("frames", [None, 3])
def test_color_images_render_with_correct_size_and_colors(frames):
    ds = color_image(frames)
    stow(ds)
    res = client.get(f"{instance_url(ds)}/rendered", params={"format": "PNG"})
    image = Image.open(io.BytesIO(res.content))
    assert image.size == (48, 64)
    assert image.getpixel((10, 5)) == (200, 0, 0)
    assert image.getpixel((10, 60)) == (0, 0, 120)


@pytest.mark.parametrize("frames", [None, 3])
def test_color_images_convert_to_jpeg(frames):
    ds = color_image(frames)
    stow(ds)
    converted = retrieve(ds, transferSyntax="JPEG")
    assert converted.PhotometricInterpretation == "YBR_FULL_422"
    assert converted.SamplesPerPixel == 3
    difference = converted.pixel_array.astype(int) - ds.pixel_array.astype(int)
    assert converted.pixel_array.shape == ds.pixel_array.shape
    assert np.abs(difference).mean() < 3

    last = frames or 1
    res = client.get(f"{instance_url(ds)}/frames/{last}", params={"transferSyntax": "JPEG"})
    assert res.status_code == 200
    assert "image/jpeg" in res.headers["content-type"]


@pytest.mark.parametrize("syntax", ["RAW", "JPEG", "JPEG2000_LOSSLESS", "RLE"])
def test_text_can_be_drawn_on_the_color_template(syntax):
    """The bundled ultrasound template is multi-frame color. Synthetic mode draws text on it."""
    template = mwl_service.get_dicom_templates_by_modality("US")[0]
    ds = DicomGeneratorService.create_dicom_from_template(
        template, transfer_syntax=syntax, patient_name="A^B", burn_in_text=True, preserve_pixel_data=True
    )
    assert ds.pixel_array.shape == template.pixel_array.shape
    assert not np.array_equal(ds.pixel_array[-1], template.pixel_array[-1])


@pytest.mark.parametrize(
    "pixels",
    [
        np.array([-1000, 0, 1000, 3000], dtype=np.int16),
        np.array([0, 4096, 30000, 65535], dtype=np.uint16),
        np.array([0, 16, 2048, 4095], dtype=np.uint16),
        np.array([0, 1, 128, 255], dtype=np.uint16),
    ],
)
def test_8bit_scaling_keeps_brightness_order(pixels):
    scaled = scale_to_8bit(pixels).astype(int)
    assert scaled[0] == 0
    assert scaled[-1] == 255
    assert (np.diff(scaled) > 0).all()
