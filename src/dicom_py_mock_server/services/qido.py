"""QIDO-RS query parameters: attribute matching and `includefield` (PS3.18 Section 8.3.4).

Matching keys can be given by keyword or by tag. Parameters that a search level does not support are
ignored, as PS3.18 requires, and reported so that the client can be warned.
"""

import fnmatch
import re
from collections.abc import Mapping
from typing import Any

from pydicom.datadict import keyword_for_tag, tag_for_keyword
from pydicom.dataset import Dataset

from dicom_py_mock_server.services.mwl_generator import MwlGeneratorService

_PATIENT_AND_STUDY = {"PatientID", "PatientName", "StudyInstanceUID"}
_SERIES = _PATIENT_AND_STUDY | {
    "AccessionNumber",
    "StudyDate",
    "StudyTime",
    "InstitutionName",
    "Modality",
    "SeriesInstanceUID",
    "SeriesNumber",
    "SeriesDescription",
    "SeriesDate",
    "SeriesTime",
    "PerformingPhysicianName",
}

# Attributes that every source of search results can provide at each level
SUPPORTED = {
    "study": _PATIENT_AND_STUDY
    | {
        "PatientBirthDate",
        "PatientSex",
        "StudyDate",
        "StudyTime",
        "AccessionNumber",
        "StudyDescription",
        "InstitutionName",
        "ReferringPhysicianName",
        "ModalitiesInStudy",
    },
    "series": _SERIES,
    "instance": _PATIENT_AND_STUDY
    | {"SeriesInstanceUID", "SeriesNumber", "Modality", "SOPInstanceUID", "SOPClassUID", "InstanceNumber"},
}

# Other spellings that this server has always accepted
_ALIASES = {
    "patient_id": "PatientID",
    "patient_name": "PatientName",
    "accession": "AccessionNumber",
    "study_uid": "StudyInstanceUID",
    "study_date": "StudyDate",
    "study_desc": "StudyDescription",
    "modality": "Modality",
}
_KEYWORDS = {keyword.lower(): keyword for level in SUPPORTED.values() for keyword in level}
_UID_KEYS = {"StudyInstanceUID", "SeriesInstanceUID", "SOPInstanceUID", "SOPClassUID"}
_DATE_KEYS = {"StudyDate", "SeriesDate", "PatientBirthDate"}
_CONTROL = re.compile(r"^(offset|limit([-_:=]\d+)?|include_?fields?)$", re.IGNORECASE)
_BULK = {"PixelData", "OverlayData", "FloatPixelData", "DoubleFloatPixelData"}


def _keyword(name: str) -> str | None:
    """Return the keyword for a parameter name given as a keyword, alias, or tag."""
    if re.fullmatch(r"[0-9a-fA-F]{8}", name):
        return keyword_for_tag(int(name, 16)) or None
    if name.lower() in _ALIASES:
        return _ALIASES[name.lower()]
    if name.lower() in _KEYWORDS:
        return _KEYWORDS[name.lower()]
    return name if tag_for_keyword(name) is not None else None


def parse_query(params: Mapping[str, Any], level: str) -> tuple[list[tuple[str, str]], list[str]]:
    """Split query parameters into (keyword, value) matching keys and ignored parameter names."""
    matching: list[tuple[str, str]] = []
    ignored: list[str] = []
    for name, value in params.items():
        if _CONTROL.match(name):
            continue
        keyword = _keyword(name)
        if keyword == "Modality" and level == "study":
            keyword = "ModalitiesInStudy"
        if keyword not in SUPPORTED[level]:
            ignored.append(name)
        elif str(value).strip():
            matching.append((keyword, str(value).strip()))
    return matching, ignored


def _matches_value(value: Any, query: str) -> bool:
    text = str(value).strip().upper()
    pattern = query.strip().upper()
    if "*" in pattern or "?" in pattern:
        return fnmatch.fnmatchcase(text, pattern)
    return text == pattern


def matches(ds: Dataset, matching: list[tuple[str, str]]) -> bool:
    """Return whether a dataset satisfies every matching key."""
    for keyword, query in matching:
        if query == "*":
            continue
        value = ds.get(keyword)
        if value is None:
            return False
        if keyword in _DATE_KEYS:
            if not MwlGeneratorService._matches_date_filter(value, query):
                return False
            continue
        values = [value] if isinstance(value, str) or not hasattr(value, "__iter__") else list(value)
        wanted = re.split(r"[,\\]", query) if keyword in _UID_KEYS else [query]
        if not any(_matches_value(v, w) for v in values for w in wanted):
            return False
    return True


def add_included_fields(result: Dataset, source: Dataset, params: Mapping[str, Any]) -> None:
    """Copy the attributes named by `includefield` that the source dataset has."""
    requested: set[str] = set()
    for name, value in params.items():
        if re.match(r"^include_?fields?$", name, re.IGNORECASE):
            items = value if isinstance(value, (list, tuple)) else [value]
            requested.update(t.strip() for item in items for t in str(item).split(",") if t.strip())
    if not requested:
        return

    include_all = any(t.lower() == "all" for t in requested)
    keywords = {_keyword(t.replace(":", "")) for t in requested}
    for element in source:
        if element.keyword and element.keyword not in _BULK and element.keyword != "QueryRetrieveLevel":
            if include_all or element.keyword in keywords:
                result.add(element)
