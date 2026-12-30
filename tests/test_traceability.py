"""Every test cited by the design documents must exist (F-39)."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
DOCUMENTS = ("gsms_020_hazard_analysis_risk_management.md", "gsms_040_traceability_matrix.md")
CITATION = re.compile(r"`(test_\w+(?:\.py)?(?:::test_\w+)?)`")


def citations():
    for document in DOCUMENTS:
        for citation in CITATION.findall((ROOT / "docs" / "design" / document).read_text(encoding="utf-8")):
            yield pytest.param(citation, id=f"{document[:8]}-{citation}")


def defines(path: Path, test_name: str) -> bool:
    return bool(re.search(rf"^(?:async )?def {test_name}\(", path.read_text(encoding="utf-8"), re.MULTILINE))


@pytest.mark.parametrize("citation", list(citations()))
def test_cited_test_exists(citation):
    """A citation is a test file (`test_x.py`), a test in one (`test_x.py::test_y`), or a test name."""
    name, _, test_name = citation.partition("::")

    if not name.endswith(".py"):
        assert any(defines(path, name) for path in (ROOT / "tests").glob("test_*.py")), f"No test named {name}"
        return
    path = ROOT / "tests" / name
    assert path.is_file(), f"No test file {name}"
    if test_name:
        assert defines(path, test_name), f"{name} has no test named {test_name}"
