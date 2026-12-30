"""Modality names and detection shared by every order interface."""

import re

# Names that clients use for a modality, mapped to the DICOM code.
# "XR" is plain radiography: it becomes DX or CR, depending on which templates are loaded.
ALIASES = {
    "PET": "PT",
    "MRI": "MR",
    "MRA": "MR",
    "MAGNETIC": "MR",
    "ULTRASOUND": "US",
    "XRAY": "XR",
    "RADIOGRAPH": "XR",
}

# Searched in this order when a description names more than one
_DETECTION_ORDER = ("PT", "MR", "CT", "US", "DX", "CR", "XA", "NM", "MG", "RF", "XR", "OT")


def normalize_modality(value: str | None, available: list[str] | None = None) -> str:
    """Return the DICOM code for a modality name, or an empty string if none was given."""
    code = str(value or "").strip().upper()
    code = "XR" if code == "X-RAY" else ALIASES.get(code, code)
    if code == "XR":
        loaded = {m.upper() for m in available or []}
        return next((m for m in ("DX", "CR") if m in loaded), "DX")
    return code


def detect_modality(*texts: str | None) -> str:
    """Find a modality in order codes or descriptions. Returns an empty string if there is none.

    Plain radiography is returned as "XR". Pass the result through `normalize_modality`.
    """
    text = " ".join(t for t in texts if t).upper()
    text = re.sub(r"\bX[- ]RAY\b", "XRAY", text)
    words = [ALIASES.get(w, w) for w in re.split(r"[^A-Z0-9]+", text) if w]
    for modality in _DETECTION_ORDER:
        if modality in words:
            return modality
        # Compounds such as MRCP or CTA
        if modality in ("MR", "CT") and any(w.startswith(modality) for w in words):
            return modality
    return ""
