"""DICOMweb refuses what it cannot fulfil, and QIDO-RS honors its filters (F-17 to F-20)."""

import pytest
from fastapi.testclient import TestClient

from dicom_py_mock_server.api.routes import mwl_service
from dicom_py_mock_server.main import app

client = TestClient(app, raise_server_exceptions=False)


@pytest.fixture(scope="module")
def study():
    mwl_service._entries.clear()
    entries = [
        mwl_service.add_entry(custom={"modality": "CT", "accession": acc, "patientId": pid, "num_instances": 2})
        for acc, pid in (("QS1", "PID-1"), ("QS2", "PID-2"))
    ]
    uid = entries[0]["study_uid"]
    meta = client.get(f"/dicomweb/studies/{uid}/metadata").json()[0]
    series, sop = meta["0020000E"]["Value"][0], meta["00080018"]["Value"][0]
    yield {
        "uid": uid,
        "other": entries[1]["study_uid"],
        "url": f"/dicomweb/studies/{uid}/series/{series}/instances/{sop}",
        "wado": f"/dicomweb/wado?requestType=WADO&studyUID={uid}&seriesUID={series}&objectUID={sop}",
    }
    mwl_service._entries.clear()


JPEG_LS = "1.2.840.10008.1.2.4.80"


@pytest.mark.parametrize(
    ("suffix", "headers"),
    [
        ("", {"accept": f'multipart/related; type="application/dicom"; transfer-syntax={JPEG_LS}'}),
        (f"?transferSyntax={JPEG_LS}", {}),
        ("", {"transfer-syntax": JPEG_LS}),
        ("/metadata", {"accept": f"application/dicom+json; transfer-syntax={JPEG_LS}"}),
        ("/frames/1", {"accept": f'multipart/related; type="application/octet-stream"; transfer-syntax={JPEG_LS}'}),
    ],
)
def test_unsupported_transfer_syntax_is_refused(study, suffix, headers):
    response = client.get(study["url"] + suffix, headers=headers)

    assert response.status_code == 406
    assert JPEG_LS in response.json()["detail"]


@pytest.mark.parametrize(
    "accept",
    [
        'multipart/related; type="application/dicom"; transfer-syntax=*',
        f"multipart/related; transfer-syntax={JPEG_LS}, multipart/related; transfer-syntax=*",
        f"multipart/related; transfer-syntax={JPEG_LS}, multipart/related; transfer-syntax=1.2.840.10008.1.2.1",
    ],
)
def test_acceptable_alternative_is_used(study, accept):
    assert client.get(study["url"], headers={"accept": accept}).status_code == 200


def test_wado_uri_refuses_what_it_cannot_return(study):
    assert client.get(study["wado"] + "&contentType=image/gif").status_code == 406
    assert client.get(study["wado"] + f"&transferSyntax={JPEG_LS}").status_code == 406
    assert client.get(study["wado"] + "&contentType=image/gif,image/png").headers["content-type"] == "image/png"


@pytest.mark.parametrize(
    ("suffix", "headers"),
    [("/rendered", {"accept": "image/gif"}), ("/rendered?format=GIF", {}), ("/frames/1/rendered?format=GIF", {})],
)
def test_unsupported_image_format_is_refused(study, suffix, headers):
    assert client.get(study["url"] + suffix, headers=headers).status_code == 406


@pytest.mark.parametrize(
    ("accept", "media_type"), [("image/png", "image/png"), ("image/jpeg", "image/jpeg"), ("*/*", "image/jpeg")]
)
def test_rendered_format_follows_accept(study, accept, media_type):
    response = client.get(study["url"] + "/rendered", headers={"accept": accept})

    assert response.headers["content-type"] == media_type


@pytest.mark.parametrize(
    "suffix", ["/rendered?frame=999", "/frames/999/rendered", "/frames/0/rendered", "/frames/999", "/frames/1,999"]
)
def test_missing_frame_is_refused(study, suffix):
    assert client.get(study["url"] + suffix).status_code == 404


def test_undecodable_pixels_are_reported(study, monkeypatch):
    def fail(self):
        raise RuntimeError("corrupt stream")

    monkeypatch.setattr("pydicom.dataset.Dataset.pixel_array", property(fail))

    response = client.get(study["url"] + "/rendered")

    assert response.status_code == 500
    assert "corrupt stream" in response.json()["detail"]


def found(query, path="/dicomweb/studies"):
    response = client.get(f"{path}?{query}")
    assert response.status_code == 200
    return response


@pytest.mark.parametrize(
    "query",
    ["00100020=NOPE", "PatientID=NOPE", "ReferringPhysicianName=NOPE", "00080050=NOPE", "PatientSex=X"],
)
def test_study_filters_by_keyword_and_tag(study, query):
    assert found(query).json() == []


def test_filter_by_tag_finds_the_match(study):
    (result,) = found("00100020=PID-1").json()

    assert result["0020000D"]["Value"] == [study["uid"]]


@pytest.mark.parametrize("path", ["/dicomweb/studies", "/dicomweb/series", "/dicomweb/instances"])
def test_uid_lists_match(study, path):
    for query in (f"StudyInstanceUID={study['uid']},1.2.3", f"0020000D=1.2.3&0020000D={study['uid']}"):
        results = found(query, path).json()

        assert results
        assert {r["0020000D"]["Value"][0] for r in results} == {study["uid"]}


def test_unsupported_filter_is_ignored_with_a_warning(study):
    response = found("KVPx=1&fuzzymatching=true&PatientID=PID-1")

    assert len(response.json()) == 1
    assert "KVPx" in response.headers["warning"]
    assert "fuzzymatching" in response.headers["warning"]
    assert "warning" not in found("PatientID=PID-1&limit=5&offset=0").headers


@pytest.mark.parametrize("path", ["/dicomweb/studies", "/dicomweb/series", "/dicomweb/instances"])
def test_includefield(study, path):
    without = found("PatientID=PID-1", path).json()[0]
    with_field = found("PatientID=PID-1&includefield=00200011", path).json()[0]
    with_all = found("PatientID=PID-1&includefield=all", path).json()[0]

    assert "00200011" in with_field
    assert set(without) <= set(with_all)
    assert "00080052" not in with_all
