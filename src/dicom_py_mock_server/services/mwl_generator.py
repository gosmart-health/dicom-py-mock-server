"""Service for generating DICOM Modality Worklist (MWL) objects and managing the active MWL list."""

import asyncio
import json
import random
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, List

import pydicom
import structlog
from pydicom.dataset import Dataset
from pydicom.sequence import Sequence
from pydicom.uid import CTImageStorage

from dicom_py_mock_server.config import AppConfig
from dicom_py_mock_server.config import config as global_config
from dicom_py_mock_server.models.template import TemplateSeriesDataset
from dicom_py_mock_server.services.fhir_imaging_client import FhirPluginClient
from dicom_py_mock_server.services.fhir_imaging_parser import FhirImagingParser
from dicom_py_mock_server.services.generator import get_random_study_description
from dicom_py_mock_server.services.modality import normalize_modality
from dicom_py_mock_server.services.person_generator import PersonGenerator
from dicom_py_mock_server.services.uid_generator import (
    generate_series_uid,
    generate_sop_instance_uid,
    generate_study_uid,
)

logger = structlog.get_logger(__name__)

MODALITY_TO_DEPARTMENT: dict[str, str] = {
    "CT": "RAD",
    "MR": "RAD",
    "DX": "RAD",
    "CR": "RAD",
    "US": "RAD",
    "MG": "RAD",
    "NM": "RAD",
    "PT": "RAD",
    "PET": "RAD",
    "XA": "CARD",
    "RF": "RAD",
    "OT": "RAD",
}


DEFAULT_DEPARTMENTS: list[dict[str, Any]] = [
    {
        "active": True,
        "department": "CARD",
        "modalities": ["US", "MR", "DX", "VL"],
        "reasons": [
            "Unstable angina",
            "Precordial pain",
            "Pleurodynia",
            "Intercostal pain",
            "Nonrheumatic aortic valve stenosis",
            "Coronary artery aneurysm",
        ],
    },
    {
        "active": True,
        "department": "ORTHO",
        "modalities": ["CT", "MR", "US", "DX", "CR", "VL"],
        "reasons": [
            "Removal of foreign body in muscle or tendon sheath",
            "Removal of implant deep or superficial",
            "Arthrotomy, glenohumeral joint",
            "Acromioplasty or acromionectomy",
            "Closed treatment of clavicular fracture",
            "Open treatment of humeral shaft fracture",
        ],
    },
    {
        "active": True,
        "department": "RAD",
        "modalities": ["CT", "MR", "US", "DX", "CR"],
        "reasons": [
            "Routine chest radiograph",
            "Abdominal screening US",
            "Pelvic CT scan with contrast",
            "Head CT non-contrast",
            "Spine lumbar MRI",
        ],
    },
    {
        "active": True,
        "department": "NEURO",
        "modalities": ["MR", "CT"],
        "reasons": [
            "Headache evaluation",
            "Stroke protocol MR",
            "Brain MRI with and without contrast",
            "Carotid artery ultrasound",
        ],
    },
]


class _MwlEntriesList(list):
    """List subclass for _entries that also clears _synthea_entries when .clear() is called."""

    def __init__(self, owner: "MwlGeneratorService") -> None:
        super().__init__()
        self._owner = owner

    def clear(self) -> None:
        super().clear()
        self._owner.clear_synthea_entries()


class MwlGeneratorService:
    """Service to generate DICOM Modality Worklist (MWL) entries and maintain an active MWL list."""

    def __init__(
        self,
        app_config: AppConfig | None = None,
        patient_generator: PersonGenerator | None = None,
        synthea_utils: Any | None = None,
        fhir_client: Any | None = None,
        fhir_parser: Any | None = None,
    ) -> None:
        self.config = app_config or global_config
        self.patient_generator = patient_generator or PersonGenerator(
            patient_suffix=self.config.patient_suffix,
            id_prefix=self.config.id_prefix,
            pn_suffix=self.config.pn_suffix,
        )
        self.synthea_utils = synthea_utils
        self.fhir_client = fhir_client or FhirPluginClient(base_url=self.config.fhir_plugin_url)
        self.fhir_parser = fhir_parser or FhirImagingParser(mwl_service=self, app_config=self.config)
        self._fhir_bundle_queue: list[dict[str, Any]] = []
        self._fhir_is_exhausted: bool = False
        self._scp_service: Any | None = None
        self.template_modalities: dict[str, dict[str, Any]] = {}
        self.dicom_templates: dict[str, list[Dataset]] = {}
        self.template_datasets_by_modality: dict[str, list[TemplateSeriesDataset]] = defaultdict(list)
        self._modality_template_indices: dict[str, int] = defaultdict(int)
        self._modality_index: int = 0
        self.departments: list[dict[str, Any]] = []

        # Initial pools of 3 physician names for each role
        self.referring_physicians: list[str] = self.patient_generator.generate_physician_pool(count=3, title="MD")
        self.performing_physicians: list[str] = self.patient_generator.generate_physician_pool(count=3, title="MD")
        self.reading_physicians: list[str] = self.patient_generator.generate_physician_pool(count=3, title="MD")

        # Synthea / persistent Patient-Study-Series records (including studies skipped by MWL gender check)
        self._synthea_entries: list[dict[str, Any]] = []
        # Active MWL in-memory storage: list of dicts with dataset, json_entry, created_at
        self._entries: list[dict[str, Any]] = _MwlEntriesList(self)

        # Auto-generation background task
        self._auto_gen_task: asyncio.Task | None = None
        self._is_auto_generating = False
        self._loop: asyncio.AbstractEventLoop | None = None

        self._load_templates()

    def set_event_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Store reference to the main asyncio event loop."""
        self._loop = loop

    def set_scp_service(self, scp_service: Any) -> None:
        """Store reference to DicomScpService for auto-push propagation."""
        self._scp_service = scp_service

    async def _fetch_fhir_bundles_if_needed(self, items_needed: int = 1) -> None:
        """Fetch more bundles from patient-imaging API if local queue has fewer than items_needed."""
        if len(self._fhir_bundle_queue) < items_needed:
            queue_len_before = len(self._fhir_bundle_queue)
            modalities = self.get_template_modalities() or None
            fetched_bundles, count = await self.fhir_client.fetch_patient_imaging(
                count=self.config.fhir_patient_count,
                modalities=modalities,
            )
            logger.info(
                "fhir_patient_imaging_fetched",
                items_returned=len(fetched_bundles),
                count=count,
                queue_depth_before=queue_len_before,
                queue_depth_after=queue_len_before + len(fetched_bundles),
            )
            self._fhir_bundle_queue.extend(fetched_bundles)
            self._fhir_is_exhausted = len(fetched_bundles) == 0 and len(self._fhir_bundle_queue) == 0

    async def _generate_one_fhir_study(self) -> dict[str, Any] | None:
        """Generate one MWL/C-FIND study entry from the local FHIR bundle queue."""
        await self._fetch_fhir_bundles_if_needed(items_needed=1)

        if not self._fhir_bundle_queue:
            logger.warning(
                "fhir_patient_imaging_exhausted",
                message="No FHIR imaging studies available from patient-imaging API; generation paused.",
            )
            return None

        bundle_data = self._fhir_bundle_queue.pop(0)
        custom_entries = self.fhir_parser.parse_bundle_to_custom_entries(bundle_data)
        if not custom_entries:
            logger.warning("fhir_bundle_has_no_usable_imaging_series")
            return None

        first_record: dict[str, Any] | None = None
        for custom_entry in custom_entries:
            entry_record = self.add_entry(custom=custom_entry)
            if entry_record is not None:
                self.register_synthea_entry(entry_record)
            else:
                entry_record = self.register_study_series_entry(custom=custom_entry)

            if entry_record:
                if first_record is None:
                    first_record = entry_record
                if self._scp_service and (
                    getattr(self._scp_service, "auto_push_ae", "")
                    or getattr(self.config, "auto_push_ae", "")
                    or getattr(global_config, "auto_push_ae", "")
                ):
                    self._scp_service.enqueue_auto_push_study(entry_record)

                logger.info(
                    "fhir_mwl_entry_activated",
                    patient_id=entry_record.get("patient_id"),
                    study_uid=entry_record.get("study_uid"),
                    accession=entry_record.get("accession"),
                    modality=entry_record.get("modality"),
                    queue_depth_remaining=len(self._fhir_bundle_queue),
                )

        return first_record

    async def seed_initial_fhir_entries(self, count: int = 1) -> list[dict[str, Any]]:
        """Prime the MWL worklist with initial entries from the FHIR plugin at startup."""
        seeded: list[dict[str, Any]] = []
        for _ in range(count):
            rec = await self._generate_one_fhir_study()
            if rec:
                seeded.append(rec)
            else:
                break
        return seeded

    def _load_templates(self) -> None:
        """Load template modalities and multi-slice DICOM templates into memory from templates_path.

        Users must organize multi-slice templates in subfolders under templates_path.
        Standalone files at the root of templates_path are disallowed and trigger an error.
        Non-image objects (e.g., SR, PR, CT dosimetry reports, non-PixelData objects) are excluded.
        Folders containing mixed modalities throw a ValueError and halt loading.
        """
        self.departments = [d for d in DEFAULT_DEPARTMENTS if d.get("active", True)]
        self.template_modalities = {}
        self.dicom_templates = {}
        self.template_datasets_by_modality = defaultdict(list)
        self._modality_template_indices = defaultdict(int)
        self._modality_index = 0

        path_obj = Path(self.config.templates_path)
        if path_obj.is_absolute():
            candidate_paths = [path_obj]
        else:
            candidate_paths = [
                path_obj,
                Path.cwd() / path_obj,
            ]
            for parent in Path(__file__).resolve().parents:
                candidate_paths.append(parent / path_obj)

        templates_dir = None
        for p in candidate_paths:
            if p.exists() and p.is_dir():
                templates_dir = p
                break

        if not templates_dir:
            logger.error("templates_path_not_found", templates_path=str(self.config.templates_path))
            return

        # 1. Check for standalone non-hidden files in the root directory
        standalone_files = [f for f in templates_dir.iterdir() if f.is_file() and not f.name.startswith(".")]
        if standalone_files:
            logger.error(
                "standalone_template_files_not_permitted",
                files=[f.name for f in standalone_files],
                templates_dir=str(templates_dir),
            )
            raise ValueError(
                f"Standalone files in root template directory '{templates_dir}' are not permitted. "
                f"Please organize DICOM series into descriptive subfolders (e.g., templates/ct_head/)."
            )

        # 2. Iterate through subdirectories
        sub_dirs = sorted([d for d in templates_dir.iterdir() if d.is_dir() and not d.name.startswith(".")])
        for sub_dir in sub_dirs:
            folder_images: list[tuple[Path, Dataset, str]] = []
            for file_path in sorted(sub_dir.rglob("*")):
                if not file_path.is_file() or file_path.name.startswith("."):
                    continue

                # Handle JSON templates if any (for backward compatibility)
                if file_path.suffix.lower() == ".json":
                    try:
                        data = json.loads(file_path.read_text(encoding="utf-8"))
                        if not isinstance(data, dict):
                            raise ValueError("expected a JSON object")
                        modality = str(data.get("modality") or file_path.stem).strip().upper()
                        self.template_modalities[modality] = {
                            "modality": modality,
                            "source": str(file_path),
                            "format": "json",
                            "data": data,
                        }
                    except (OSError, ValueError) as exc:
                        logger.warning("skipping_bad_template_file", path=str(file_path), error=str(exc))
                    continue

                # Attempt to read as DICOM
                try:
                    ds = pydicom.dcmread(file_path, force=True)
                except Exception as exc:
                    logger.debug("skipping_non_dicom_file", path=str(file_path), error=str(exc))
                    continue

                # Ensure dataset has file_meta TransferSyntaxUID for decoding
                if not hasattr(ds, "file_meta") or not getattr(ds.file_meta, "TransferSyntaxUID", None):
                    if not hasattr(ds, "file_meta"):
                        from pydicom.dataset import FileMetaDataset

                        ds.file_meta = FileMetaDataset()
                    from pydicom.uid import ExplicitVRLittleEndian, ImplicitVRLittleEndian

                    ds.file_meta.TransferSyntaxUID = (
                        ImplicitVRLittleEndian if getattr(ds, "is_implicit_VR", True) else ExplicitVRLittleEndian
                    )

                # Filter non-image objects:
                # - Must have PixelData attribute
                # - Must not be PR, SR, KO, DOC, Dose SR
                if not hasattr(ds, "PixelData") or not ds.PixelData:
                    logger.info(
                        "skipped_non_image_template_file",
                        folder=sub_dir.name,
                        file=file_path.name,
                        reason="missing_pixel_data",
                    )
                    continue

                mod = str(getattr(ds, "Modality", "")).strip().upper()
                sop_uid = str(getattr(ds, "SOPClassUID", ""))
                sop_name = str(getattr(getattr(ds, "SOPClassUID", None), "name", ""))
                if (
                    mod in ("PR", "SR", "KO", "DOC")
                    or "Presentation" in sop_name
                    or sop_uid.startswith("1.2.840.10008.5.1.4.1.1.88.")
                    or sop_uid.startswith("1.2.840.10008.5.1.4.1.1.11.")
                ):
                    logger.info(
                        "skipped_non_image_template_file",
                        folder=sub_dir.name,
                        file=file_path.name,
                        modality=mod,
                        sop_class=sop_uid,
                    )
                    continue

                if not mod:
                    mod = "CT"

                folder_images.append((file_path, ds, mod))

            if not folder_images:
                continue

            # Modality purity validation: all images in folder must have the same modality
            distinct_modalities = {mod for _, _, mod in folder_images}
            if len(distinct_modalities) > 1:
                err_msg = (
                    f"Mixed modalities detected in template folder '{sub_dir.name}': "
                    f"{sorted(distinct_modalities)}. All files in a template folder must belong to the same modality."
                )
                logger.error(
                    "mixed_modalities_in_template_folder",
                    folder=sub_dir.name,
                    modalities=sorted(distinct_modalities),
                )
                raise ValueError(err_msg)

            folder_modality = next(iter(distinct_modalities))

            # Group images by SeriesInstanceUID (supporting multi-series studies in a folder)
            series_groups: dict[str, list[Dataset]] = defaultdict(list)
            for _, ds, _ in folder_images:
                series_uid = str(getattr(ds, "SeriesInstanceUID", "default"))
                series_groups[series_uid].append(ds)

            # Sort function for slices
            def slice_sort_key(the_slice: Dataset) -> tuple:
                try:
                    in_num = int(getattr(the_slice, "InstanceNumber", 0) or 0)
                except (ValueError, TypeError):
                    in_num = 0
                try:
                    sl_loc = float(getattr(the_slice, "SliceLocation", 0.0) or 0.0)
                except (ValueError, TypeError):
                    sl_loc = 0.0
                ipp: List[Any] | None = getattr(the_slice, "ImagePositionPatient", None)
                z_val = 0.0
                if ipp and len(ipp) >= 3:
                    try:
                        z_val = float(ipp[2])
                    except (ValueError, TypeError):
                        z_val = 0.0
                return in_num, sl_loc, z_val

            for _series_uid, slices in series_groups.items():
                sorted_slices = sorted(slices, key=slice_sort_key)
                sample = sorted_slices[0]
                s_num: Any = getattr(sample, "SeriesNumber", None)
                try:
                    s_num = int(s_num) if s_num is not None else None
                except (ValueError, TypeError):
                    s_num = None

                series_name = (
                    f"{sub_dir.name}_{s_num}" if len(series_groups) > 1 and s_num is not None else sub_dir.name
                )
                orig_study_desc = None
                for s in sorted_slices:
                    val = getattr(s, "StudyDescription", None)
                    if val is not None and str(val).strip():
                        orig_study_desc = str(val).strip()
                        break

                from pydicom.uid import ExplicitVRLittleEndian, ImplicitVRLittleEndian

                sample_ts = getattr(getattr(sample, "file_meta", None), "TransferSyntaxUID", None)
                if not sample_ts:
                    sample_ts = (
                        ImplicitVRLittleEndian if getattr(sample, "is_implicit_VR", True) else ExplicitVRLittleEndian
                    )
                sample_sop = getattr(sample, "SOPClassUID", None) or getattr(
                    getattr(sample, "file_meta", None), "MediaStorageSOPClassUID", None
                )
                sample_sex = None
                for s in sorted_slices:
                    sex_val = getattr(s, "PatientSex", None)
                    if sex_val is not None and str(sex_val).strip():
                        sample_sex = str(sex_val).strip().upper()
                        break

                template_series = TemplateSeriesDataset(
                    name=series_name,
                    modality=folder_modality,
                    slices=sorted_slices,
                    source_dir=sub_dir,
                    series_instance_uid=str(getattr(sample, "SeriesInstanceUID", "")) or None,
                    series_number=s_num,
                    series_description=str(getattr(sample, "SeriesDescription", "")) or None,
                    study_instance_uid=str(getattr(sample, "StudyInstanceUID", "")) or None,
                    study_description=orig_study_desc,
                    rows=int(getattr(sample, "Rows", 512)),
                    columns=int(getattr(sample, "Columns", 512)),
                    transfer_syntax=str(sample_ts) if sample_ts else None,
                    sop_class_uid=str(sample_sop) if sample_sop else None,
                    patient_sex=sample_sex,
                )
                self.template_datasets_by_modality[folder_modality].append(template_series)
                if folder_modality not in self.dicom_templates:
                    self.dicom_templates[folder_modality] = []
                self.dicom_templates[folder_modality].append(sorted_slices[0])
                self.template_modalities[folder_modality] = {
                    "modality": folder_modality,
                    "source": str(sub_dir),
                    "format": "dicom_series",
                    "slice_count": len(sorted_slices),
                    "transfer_syntax": str(sample_ts) if sample_ts else None,
                    "sop_class_uid": str(sample_sop) if sample_sop else None,
                    "patient_sex": sample_sex,
                }

                logger.info(
                    "loaded_template_series",
                    folder=sub_dir.name,
                    modality=folder_modality,
                    series_number=s_num,
                    slice_count=len(sorted_slices),
                    transfer_syntax=str(sample_ts) if sample_ts else None,
                    sop_class_uid=str(sample_sop) if sample_sop else None,
                    patient_sex=sample_sex,
                )

        logger.info(
            "mwl_template_modalities_loaded",
            loaded_modalities=list(self.template_modalities.keys()),
            datasets_per_modality={m: len(ds) for m, ds in self.template_datasets_by_modality.items()},
        )

    def clear_synthea_entries(self):
        self._synthea_entries.clear()

    @staticmethod
    def set_perf_phys(ds: Dataset, entry: dict, json_e: dict):
        perf_phys = entry.get("performing_physician")
        if not perf_phys and "00081050" in json_e and json_e["00081050"].get("Value"):
            perf_raw = json_e["00081050"]["Value"][0]
            perf_phys = perf_raw.get("Alphabetic", "") if isinstance(perf_raw, dict) else perf_raw
        if perf_phys:
            ds.PerformingPhysicianName = perf_phys

    def get_template_modalities(self) -> list[str]:
        """Get the list of currently loaded in-memory template modalities."""
        if self.template_datasets_by_modality:
            return sorted(self.template_datasets_by_modality.keys())
        return sorted(self.template_modalities.keys())

    def resolve_modality(self, modality: str | None) -> str:
        """Return the DICOM code for a modality name, choosing DX or CR for plain radiography."""
        return normalize_modality(modality, self.get_template_modalities())

    def order_error(self, modality: str | None, sex: str | None = None) -> str | None:
        """Explain why an order cannot be scheduled, or return None if it can.

        Every order interface uses this check, so the same order gets the same answer from each.
        """
        available = ", ".join(self.get_template_modalities()) or "none"
        code = self.resolve_modality(modality)
        if not code:
            return (
                "Could not determine the modality. Send a modality code, or name the modality in the "
                f"procedure description. Available: {available}."
            )
        if not self.has_modality_template(code):
            return (
                f"No template images available for modality '{code}'. Available: {available}. "
                f"Use one of these, or add a {code} template series to the templates folder."
            )
        series = self.template_datasets_by_modality.get(code, [])
        if sex and not any(self._is_us_gender_compatible(code, sex, s) for s in series or [None]):
            return (
                f"No {code} template is usable for a patient of sex '{sex}': the loaded templates are "
                f"female only. Add a {code} template series for this sex, or check the patient's sex."
            )
        return None

    def get_template_datasets_by_modality(self, modality: str) -> list[TemplateSeriesDataset]:
        """Get in-memory loaded multi-slice template datasets for a specific modality."""
        mod_upper = modality.upper()
        if mod_upper in self.template_datasets_by_modality:
            return self.template_datasets_by_modality[mod_upper]
        return [ts for datasets in self.template_datasets_by_modality.values() for ts in datasets]

    def has_modality_template(self, modality: str | None) -> bool:
        """Check if template images or metadata are available for the given modality."""
        if not modality:
            return False
        mod_upper = str(modality).strip().upper()
        return mod_upper in [m.upper() for m in self.get_template_modalities()]

    def get_dicom_templates_by_modality(self, modality: str) -> list[Dataset]:
        """Get in-memory loaded DICOM template datasets for a specific modality.

        If no template dataset exists specifically for `modality`, fall back to any available
        loaded DICOM template dataset, so template-based synthesis is always used.
        """
        mod_upper = modality.upper()
        if mod_upper in self.dicom_templates:
            return self.dicom_templates[mod_upper]

        all_templates = [ds for sublist in self.dicom_templates.values() for ds in sublist]
        return all_templates

    def get_current_rate_per_hr(self, current_time: datetime | None = None) -> float:
        """Calculate the current MWL entry creation rate based on local machine time.

        Business hours: 9 am - 5 pm (09:00 <= hour < 17:00) local time -> 100% rate.
        After hours: Before 9 am or at/after 5 pm local time -> 5% rate.
        """
        if current_time is None:
            current_time = datetime.now()

        local_hour = current_time.hour
        if 9 <= local_hour < 17:
            return float(self.config.mwl_rate_per_hr)
        else:
            return float(self.config.mwl_rate_per_hr) * 0.05

    def _is_us_gender_compatible(
        self,
        modality: str | None,
        patient_sex: str | None,
        template_series: TemplateSeriesDataset | None = None,
    ) -> bool:
        """Validate gender compatibility for US modality templates.

        Specific to US modality: if the US template's PatientSex (0010,0040) is 'F'
        and the MWL patient gender is not 'F', return False so the MWL entry is not generated.
        """
        if str(modality or "").strip().upper() != "US":
            return True

        template_sex: str | None = None
        if template_series is not None and str(template_series.modality).strip().upper() == "US":
            template_sex = template_series.patient_sex
            if not template_sex and template_series.slices:
                raw_sex = getattr(template_series.slices[0], "PatientSex", None)
                if raw_sex is not None:
                    template_sex = str(raw_sex).strip().upper()

        if not template_sex:
            us_series = self.template_datasets_by_modality.get("US", [])
            if us_series:
                template_sex = us_series[0].patient_sex
                if not template_sex and us_series[0].slices:
                    raw_sex = getattr(us_series[0].slices[0], "PatientSex", None)
                    if raw_sex is not None:
                        template_sex = str(raw_sex).strip().upper()

        if not template_sex:
            us_mod_info = self.template_modalities.get("US", {})
            if isinstance(us_mod_info, dict):
                raw_sex = us_mod_info.get("patient_sex")
                if raw_sex is not None:
                    template_sex = str(raw_sex).strip().upper()

        if not template_sex:
            us_ds_list = self.dicom_templates.get("US", [])
            if us_ds_list:
                raw_sex = getattr(us_ds_list[0], "PatientSex", None)
                if raw_sex is not None:
                    template_sex = str(raw_sex).strip().upper()

        if str(template_sex or "").strip().upper() == "F":
            return str(patient_sex or "").strip().upper() == "F"

        return True

    def generate_json(
        self,
        custom: dict[str, Any] | None = None,
        scheduled_at: datetime | None = None,
        template_series: TemplateSeriesDataset | None = None,
        enforce_us_gender: bool = True,
    ) -> dict[str, Any] | None:
        """Generate a single MWL DICOM Web JSON entry matching mwlEntryGenerator.ts format.

        Returns None if no template file is loaded.
        """
        if not self.template_modalities and not self.dicom_templates:
            logger.error(
                "mwl_template_not_found_cannot_generate_entry",
                templates_path=str(self.config.templates_path),
            )
            return None

        now = scheduled_at or datetime.now()

        # Determine modality
        incremented_modality_index = False
        if custom and "modality" in custom:
            modality = str(custom["modality"]).strip().upper()
        elif template_series:
            modality = template_series.modality
        else:
            available_modalities = self.get_template_modalities()
            if available_modalities:
                idx = self._modality_index % len(available_modalities)
                self._modality_index += 1
                incremented_modality_index = True
                modality = available_modalities[idx]
            else:
                modality = "CT"

        if (
            template_series is None or str(template_series.modality).strip().upper() != modality.upper()
        ) and modality in self.template_datasets_by_modality:
            series_list = self.template_datasets_by_modality[modality]
            if series_list:
                template_series = series_list[0]

        is_synthetic = getattr(self.config, "synthetic_mode", False)
        if is_synthetic:
            description = get_random_study_description(modality)
        else:
            if template_series:
                description = template_series.study_description or ""
            else:
                description = get_random_study_description(modality)

        department_name = MODALITY_TO_DEPARTMENT.get(modality.upper(), "RAD")

        # Patient demographics
        patient = self.patient_generator.generate(is_patient=True)

        # Physician demographics - randomly pick from startup-generated pools
        referring_name = (
            random.choice(self.referring_physicians)
            if self.referring_physicians
            else self.patient_generator.generate_physician("MD").name
        )
        performing_name = (
            random.choice(self.performing_physicians)
            if self.performing_physicians
            else self.patient_generator.generate_physician("MD").name
        )
        reading_name = (
            random.choice(self.reading_physicians)
            if self.reading_physicians
            else self.patient_generator.generate_physician("MD").name
        )
        institution = self.config.institution_name

        # IDs and UIDs
        is_fhir = str(getattr(self.config, "generator_mode", "")).strip().lower() == "fhir"
        id_prefix = "" if is_fhir else self.config.id_prefix
        accession = PersonGenerator.generate_random_id(8, prefix=id_prefix)
        sps_id = PersonGenerator.generate_random_id(5)
        req_proc_id = PersonGenerator.generate_random_id(4)

        start_date = now.strftime("%Y%m%d")
        start_time = now.strftime("%H%M%S")
        end_dt = now + timedelta(minutes=30)
        end_date = end_dt.strftime("%Y%m%d")
        end_time = end_dt.strftime("%H%M%S")

        patient_name = patient.name
        patient_id = patient.mrn
        dob_str = patient.dob.strftime("%Y%m%d")
        sex = patient.gender
        explicit_sex = (custom.get("sex") or custom.get("gender")) if custom else None
        if not explicit_sex and modality.upper() == "US":
            us_t_sex = str(getattr(template_series, "patient_sex", "") or "").strip().upper()
            if not us_t_sex and "US" in self.template_modalities:
                us_t_sex = str(self.template_modalities["US"].get("patient_sex", "") or "").strip().upper()
            if us_t_sex in ("F", "M"):
                sex = us_t_sex
        scheduled_station_ae = "ZEN_SNAP_MD"
        scheduled_station_name = "ZenSnapMD 4.1"

        # Apply overrides if custom dictionary provided
        custom_study_uid = None
        if custom:
            patient_name = (
                custom.get("patient_name") or custom.get("patientName") or custom.get("patient") or patient_name
            )
            patient_id = custom.get("patient_id") or custom.get("patientId") or custom.get("mrn") or patient_id
            if custom.get("dob") or custom.get("birth_date") or custom.get("birthDate"):
                dob_val = custom.get("dob") or custom.get("birth_date") or custom.get("birthDate")
                if isinstance(dob_val, (datetime, date)):
                    dob_str = dob_val.strftime("%Y%m%d")
                else:
                    dob_str = str(dob_val).replace("-", "")
            sex = custom.get("sex") or custom.get("gender") or sex
            modality = str(custom.get("modality") or modality).strip().upper()
            accession = (
                custom.get("accession_number") or custom.get("accessionNumber") or custom.get("accession") or accession
            )
            custom_study_uid = custom.get("studyUid") or custom.get("study_uid")
            custom_desc = (
                custom.get("studyDescription")
                or custom.get("study_description")
                or custom.get("description")
                or custom.get("reason")
            )
            if custom_desc is not None:
                description = custom_desc
            department_name = custom.get("department") or department_name
            referring_name = custom.get("referringPhysician") or custom.get("referring_physician") or referring_name
            performing_name = (
                custom.get("performingPhysician")
                or custom.get("performing_physician")
                or custom.get("attendingPhysician")
                or performing_name
            )
            reading_name = custom.get("readingPhysician") or custom.get("reading_physician") or reading_name
            institution = (
                custom.get("institutionName")
                or custom.get("institution_name")
                or custom.get("institution")
                or institution
            )
            if custom.get("studyDate"):
                if isinstance(custom["studyDate"], datetime):
                    start_date = custom["studyDate"].strftime("%Y%m%d")
                    start_time = custom["studyDate"].strftime("%H%M%S")
                    custom_end_dt = custom["studyDate"] + timedelta(minutes=30)
                    end_date = custom_end_dt.strftime("%Y%m%d")
                    end_time = custom_end_dt.strftime("%H%M%S")
                elif isinstance(custom["studyDate"], str):
                    clean_d = str(custom["studyDate"]).replace("-", "").strip()
                    if len(clean_d) >= 8:
                        start_date = clean_d[:8]
                        end_date = start_date
            if custom.get("studyTime") and isinstance(custom["studyTime"], str):
                clean_t = str(custom["studyTime"]).replace(":", "").strip()
                if len(clean_t) >= 6:
                    start_time = clean_t[:6]
                    end_time = start_time

        if enforce_us_gender and not self._is_us_gender_compatible(modality, sex, template_series):
            if incremented_modality_index:
                self._modality_index -= 1
            logger.info(
                "skipped_us_mwl_entry_due_to_gender_mismatch",
                modality=modality,
                patient_sex=sex,
                template_sex=getattr(template_series, "patient_sex", "F"),
            )
            return None

        study_uid = custom_study_uid or generate_study_uid(patient_name, patient_id, accession)
        series_uid = generate_series_uid(study_uid, 1)
        sop_instance_uid = generate_sop_instance_uid(series_uid, 1)

        desc_val = [description] if description else [""]

        json_entry = {
            "00080005": {"vr": "CS", "Value": ["ISO_IR 192"]},
            "00080018": {"vr": "UI", "Value": [sop_instance_uid]},
            "00080050": {"vr": "SH", "Value": [accession]},
            "00080060": {"vr": "CS", "Value": [modality]},
            "00080080": {"vr": "LO", "Value": [institution]},
            "00080090": {"vr": "PN", "Value": [{"Alphabetic": referring_name}]},
            "00081030": {"vr": "LO", "Value": desc_val},
            "00081040": {"vr": "LO", "Value": [department_name]},
            "00081050": {"vr": "PN", "Value": [{"Alphabetic": performing_name}]},
            "00081060": {"vr": "PN", "Value": [{"Alphabetic": reading_name}]},
            "00100010": {"vr": "PN", "Value": [{"Alphabetic": patient_name}]},
            "00100020": {"vr": "LO", "Value": [patient_id]},
            "00100030": {"vr": "DA", "Value": [dob_str]},
            "00100040": {"vr": "CS", "Value": [sex]},
            "00101000": {"vr": "LO", "Value": [""]},
            "00101030": {"vr": "DS", "Value": ["0"]},
            "00102000": {"vr": "LO", "Value": [""]},
            "00102110": {"vr": "LO", "Value": [""]},
            "001021B0": {"vr": "LT", "Value": ""},
            "0020000D": {"vr": "UI", "Value": [study_uid]},
            "00321032": {"vr": "PN", "Value": [{"Alphabetic": referring_name}]},
            "00321060": {"vr": "LO", "Value": desc_val},
            "00321064": {
                "vr": "SQ",
                "Value": [
                    {
                        "00080100": {"vr": "SH", "Value": ["18804247"]},
                        "00080102": {"vr": "SH", "Value": ""},
                        "00080104": {"vr": "LO", "Value": desc_val},
                    }
                ],
            },
            "00380010": {"vr": "SH", "Value": [accession]},
            "00400009": {"vr": "SH", "Value": [sps_id]},
            "00400100": {
                "vr": "SQ",
                "Value": [
                    {
                        "00080060": {"vr": "CS", "Value": [modality]},
                        "00400001": {"vr": "AE", "Value": [scheduled_station_ae]},
                        "00400002": {"vr": "DA", "Value": [start_date]},
                        "00400003": {"vr": "TM", "Value": [start_time]},
                        "00400004": {"vr": "DA", "Value": [end_date]},
                        "00400005": {"vr": "TM", "Value": [end_time]},
                        "00400006": {"vr": "PN", "Value": [{"Alphabetic": performing_name}]},
                        "00400007": {"vr": "LO", "Value": desc_val},
                        "00400008": {
                            "vr": "SQ",
                            "Value": [
                                {
                                    "00080100": {"vr": "SH", "Value": ["18804247"]},
                                    "00080102": {"vr": "SH", "Value": None},
                                    "00080104": {"vr": "LO", "Value": desc_val},
                                }
                            ],
                        },
                        "00400009": {"vr": "SH", "Value": [sps_id]},
                        "00400010": {"vr": "SH", "Value": [scheduled_station_name]},
                    }
                ],
            },
            "00401001": {"vr": "SH", "Value": [req_proc_id]},
        }

        return json_entry

    def generate_dataset(
        self, custom: dict[str, Any] | None = None, scheduled_at: datetime | None = None
    ) -> Dataset | None:
        """Generate a pydicom Dataset representing the Modality Worklist entry."""
        json_entry: dict[str, Any] | None = self.generate_json(custom=custom, scheduled_at=scheduled_at)
        if not json_entry:
            return None
        return self.json_to_dataset(json_entry)

    @staticmethod
    def json_to_dataset(json_entry: dict[str, Any]) -> Dataset:
        """Convert DICOM Web JSON dictionary to a pydicom Dataset."""
        ds = Dataset()

        # Specific Character Set
        ds.SpecificCharacterSet = json_entry["00080005"]["Value"][0]
        # Accession Number
        ds.AccessionNumber = json_entry["00080050"]["Value"][0]
        # Modality
        ds.Modality = json_entry["00080060"]["Value"][0]
        # Institution Name
        ds.InstitutionName = json_entry["00080080"]["Value"][0]
        # The Referring Physician's Name
        ref_pn = json_entry["00080090"]["Value"][0]
        ds.ReferringPhysicianName = ref_pn.get("Alphabetic", "") if isinstance(ref_pn, dict) else ref_pn
        # Performing Physician's Name
        if "00081050" in json_entry and json_entry["00081050"].get("Value"):
            perf_pn = json_entry["00081050"]["Value"][0]
            ds.PerformingPhysicianName = perf_pn.get("Alphabetic", "") if isinstance(perf_pn, dict) else perf_pn
        # Name of Physician(s) Reading Study
        if "00081060" in json_entry and json_entry["00081060"].get("Value"):
            read_pn = json_entry["00081060"]["Value"][0]
            ds.NameOfPhysiciansReadingStudy = read_pn.get("Alphabetic", "") if isinstance(read_pn, dict) else read_pn
        # Study Description
        ds.StudyDescription = json_entry["00081030"]["Value"][0]
        # Institutional Department Name
        ds.InstitutionalDepartmentName = json_entry["00081040"]["Value"][0]

        # Patient Module
        pat_pn = json_entry["00100010"]["Value"][0]
        ds.PatientName = pat_pn.get("Alphabetic", "") if isinstance(pat_pn, dict) else pat_pn
        ds.PatientID = json_entry["00100020"]["Value"][0]
        ds.PatientBirthDate = json_entry["00100030"]["Value"][0]
        ds.PatientSex = json_entry["00100040"]["Value"][0]

        # Study Instance UID
        ds.StudyInstanceUID = json_entry["0020000D"]["Value"][0]
        # Requested Procedure Description
        ds.RequestedProcedureDescription = json_entry["00321060"]["Value"][0]
        # Requested Procedure ID
        ds.RequestedProcedureID = json_entry["00401001"]["Value"][0]

        # Scheduled Procedure Step Sequence (0040,0100)
        sps_json_list = json_entry["00400100"]["Value"]
        sps_sequence = Sequence()
        for sps_item in sps_json_list:
            sps_ds = Dataset()
            sps_ds.Modality = sps_item["00080060"]["Value"][0]
            sps_ds.ScheduledStationAETitle = sps_item["00400001"]["Value"][0]
            sps_ds.ScheduledProcedureStepStartDate = sps_item["00400002"]["Value"][0]
            sps_ds.ScheduledProcedureStepStartTime = sps_item["00400003"]["Value"][0]
            if "00400004" in sps_item and sps_item["00400004"].get("Value"):
                sps_ds.ScheduledProcedureStepEndDate = sps_item["00400004"]["Value"][0]
            if "00400005" in sps_item and sps_item["00400005"].get("Value"):
                sps_ds.ScheduledProcedureStepEndTime = sps_item["00400005"]["Value"][0]
            sps_raw_perf = sps_item["00400006"]["Value"]
            if isinstance(sps_raw_perf, list) and len(sps_raw_perf) > 0:
                sps_perf_val = sps_raw_perf[0]
            else:
                sps_perf_val = sps_raw_perf
            sps_ds.ScheduledPerformingPhysicianName = (
                sps_perf_val.get("Alphabetic", "") if isinstance(sps_perf_val, dict) else sps_perf_val
            )
            sps_ds.ScheduledProcedureStepDescription = sps_item["00400007"]["Value"][0]
            sps_ds.ScheduledProcedureStepID = sps_item["00400009"]["Value"][0]
            sps_ds.ScheduledStationName = sps_item["00400010"]["Value"][0]
            sps_sequence.append(sps_ds)

        ds.ScheduledProcedureStepSequence = sps_sequence

        # Also set StudyDate and StudyTime on MWL dataset matching SPS start date/time
        if len(sps_sequence) > 0:
            first_sps = sps_sequence[0]
            if hasattr(first_sps, "ScheduledProcedureStepStartDate"):
                ds.StudyDate = first_sps.ScheduledProcedureStepStartDate
            if hasattr(first_sps, "ScheduledProcedureStepStartTime"):
                ds.StudyTime = first_sps.ScheduledProcedureStepStartTime
        return ds

    def purge_expired_entries(self, current_time: datetime | None = None) -> int:
        """Purge MWL entries older than GOSMART_MS_MWL_WINDOW_HR hours."""
        if current_time is None:
            current_time = datetime.now()

        cutoff = current_time - timedelta(hours=self.config.mwl_window_hr)
        initial_count = len(self._entries)
        self._entries[:] = [e for e in self._entries if e.get("created_at", current_time) >= cutoff]
        purged = initial_count - len(self._entries)
        if purged > 0:
            logger.info("purged_expired_mwl_entries", count=purged, remaining=len(self._entries))
        return purged

    def remove_entry(
        self,
        accession: str | None = None,
        study_uid: str | None = None,
        patient_id: str | None = None,
    ) -> int:
        """Remove MWL entries matching accession, study_uid, or patient_id (used for cancellations)."""
        if not accession and not study_uid and not patient_id:
            return 0

        def _should_remove(e: dict[str, Any]) -> bool:
            if accession and str(e.get("accession", "")).strip() == str(accession).strip():
                return True
            if study_uid and str(e.get("study_uid", "")).strip() == str(study_uid).strip():
                return True
            if (
                patient_id
                and str(e.get("patient_id", "")).strip() == str(patient_id).strip()
                and not accession
                and not study_uid
            ):
                return True
            return False

        initial_count = len(self._entries)
        self._entries[:] = [e for e in self._entries if not _should_remove(e)]
        self._synthea_entries[:] = [e for e in self._synthea_entries if not _should_remove(e)]
        removed = initial_count - len(self._entries)
        if removed > 0:
            logger.info(
                "removed_mwl_entries_on_cancellation", removed=removed, accession=accession, study_uid=study_uid
            )
        return removed

    def build_study_series_record(
        self,
        custom: dict[str, Any] | None = None,
        scheduled_at: datetime | None = None,
        enforce_us_gender: bool = True,
        template_series: Any | None = None,
    ) -> dict[str, Any] | None:
        """Build a complete study/series entry record dictionary without mutating _entries.

        `template_series` keeps a given template instead of taking the next one in turn.
        """
        now = datetime.now()

        # Determine modality or cycle round-robin across available template modalities
        incremented_modality_index = False
        if custom and "modality" in custom:
            modality_val = self.resolve_modality(custom["modality"])
            if self.get_template_modalities() and not self.has_modality_template(modality_val):
                # Never stand in another modality's images for the one that was ordered
                logger.warning("mwl_entry_rejected", reason=self.order_error(modality_val))
                return None
            custom = {**custom, "modality": modality_val}
        else:
            available_modalities = self.get_template_modalities()
            if available_modalities:
                idx = self._modality_index % len(available_modalities)
                self._modality_index += 1
                incremented_modality_index = True
                modality_val = available_modalities[idx]
            else:
                modality_val = "CT"

        incremented_template_index = False
        templates_for_mod = self.template_datasets_by_modality.get(modality_val, [])
        sex = (custom.get("sex") or custom.get("gender")) if custom else None
        if sex and enforce_us_gender:
            usable = [s for s in templates_for_mod if self._is_us_gender_compatible(modality_val, sex, s)]
            templates_for_mod = usable or templates_for_mod
        if template_series is not None:
            selected_template_series = template_series
        elif not templates_for_mod and self.template_datasets_by_modality:
            all_templates = [ts for sub in self.template_datasets_by_modality.values() for ts in sub]
            selected_template_series = all_templates[0] if all_templates else None
        elif templates_for_mod:
            # Sequential round-robin selection per modality
            idx = self._modality_template_indices[modality_val] % len(templates_for_mod)
            self._modality_template_indices[modality_val] += 1
            incremented_template_index = True
            selected_template_series = templates_for_mod[idx]
        else:
            selected_template_series = None

        json_entry = self.generate_json(
            custom=custom,
            scheduled_at=scheduled_at,
            template_series=selected_template_series,
            enforce_us_gender=enforce_us_gender,
        )
        if not json_entry:
            if incremented_modality_index:
                self._modality_index -= 1
            if incremented_template_index:
                self._modality_template_indices[modality_val] -= 1
            if not self.template_modalities and not self.dicom_templates:
                logger.error("cannot_add_mwl_entry_due_to_missing_template", custom=custom)
            return None

        dataset = self.json_to_dataset(json_entry)

        # Determine instance count
        custom_instances: str | None = custom.get("num_instances") or custom.get("numInstances") if custom else None
        if custom_instances is not None:
            num_instances = int(custom_instances)
        elif getattr(self.config, "synthetic_mode", False):
            # Synthetic mode honors min_slices and max_slices
            num_instances = random.randint(self.config.min_slices, self.config.max_slices)
        elif selected_template_series is not None:
            # Non-synthetic mode: send whole images in series for exact number
            num_instances = selected_template_series.slice_count
        else:
            num_instances = random.randint(self.config.min_slices, self.config.max_slices)

        default_sn = (
            selected_template_series.series_number
            if selected_template_series and selected_template_series.series_number is not None
            else 1
        )
        custom_sn = (custom.get("seriesNumber") or custom.get("series_number") or default_sn) if custom else default_sn
        custom_suid = (custom.get("seriesUid") or custom.get("series_uid")) if custom else None
        series_description = (custom.get("seriesDescription") or custom.get("series_description")) if custom else None

        ref_val = json_entry["00080090"]["Value"][0]
        ref_name = ref_val.get("Alphabetic", "") if isinstance(ref_val, dict) else ref_val
        perf_val = json_entry.get("00081050", {}).get("Value", [""])[0]
        perf_name = perf_val.get("Alphabetic", "") if isinstance(perf_val, dict) else perf_val
        read_val = json_entry.get("00081060", {}).get("Value", [""])[0]
        read_name = read_val.get("Alphabetic", "") if isinstance(read_val, dict) else read_val
        inst_name = json_entry.get("00080080", {}).get("Value", [""])[0]
        dicom_template = (
            selected_template_series.slices[0] if selected_template_series and selected_template_series.slices else None
        )
        study_desc_val = json_entry.get("00081030", {}).get("Value", [None])[0] or None
        sps_seq = json_entry.get("00400100", {}).get("Value", [{}])[0]
        study_date_val = sps_seq.get("00400002", {}).get("Value", [""])[0]
        study_time_val = sps_seq.get("00400003", {}).get("Value", [""])[0]
        dob_val = json_entry.get("00100030", {}).get("Value", [""])[0]
        sex_val = json_entry.get("00100040", {}).get("Value", [""])[0]

        entry_record = {
            "json_entry": json_entry,
            "dataset": dataset,
            "template_series": selected_template_series,
            "template_dataset": dicom_template,
            "created_at": now if custom else (scheduled_at or now),
            "patient_id": json_entry["00100020"]["Value"][0],
            "patient_name": json_entry["00100010"]["Value"][0].get("Alphabetic", ""),
            "patient_birth_date": dob_val,
            "patient_sex": sex_val,
            "accession": json_entry["00080050"]["Value"][0],
            "modality": modality_val,
            "study_uid": json_entry["0020000D"]["Value"][0],
            "study_date": study_date_val,
            "study_time": study_time_val,
            "study_description": study_desc_val,
            "series_uid": custom_suid or generate_series_uid(json_entry["0020000D"]["Value"][0], custom_sn),
            "series_number": int(custom_sn),
            "series_description": series_description
            or (
                selected_template_series.series_description
                if selected_template_series and selected_template_series.series_description
                else f"{modality_val} Series"
            ),
            "referring_physician": ref_name,
            "performing_physician": perf_name,
            "reading_physician": read_name,
            "institution_name": inst_name,
            "num_instances": num_instances,
            "transfer_syntax": (custom or {}).get("transfer_syntax") or (custom or {}).get("transferSyntax"),
        }
        return entry_record

    def register_synthea_entry(self, entry_record: dict[str, Any]) -> dict[str, Any]:
        """Register or update a patient-study-series entry record in _synthea_entries."""
        s_uid = str(entry_record.get("study_uid", ""))
        ser_uid = str(entry_record.get("series_uid", ""))
        for idx, existing in enumerate(self._synthea_entries):
            if str(existing.get("study_uid", "")) == s_uid and str(existing.get("series_uid", "")) == ser_uid:
                self._synthea_entries[idx] = entry_record
                return entry_record
        self._synthea_entries.append(entry_record)
        return entry_record

    def register_study_series_entry(
        self, custom: dict[str, Any], scheduled_at: datetime | None = None
    ) -> dict[str, Any] | None:
        """Build a patient-study-series record (without US gender rejection) and register it in _synthea_entries."""
        record = self.build_study_series_record(
            custom=custom,
            scheduled_at=scheduled_at,
            enforce_us_gender=False,
        )
        if record is not None:
            self.register_synthea_entry(record)
        return record

    def _find_ordered_entries(self, custom: dict[str, Any] | None) -> list[dict[str, Any]]:
        """Return the active entries that a new order with these details replaces.

        An order is identified by its accession number. A study with several series shares one,
        so details that name a series match only that series.
        """
        if not custom:
            return []
        accession = str(
            custom.get("accession_number") or custom.get("accessionNumber") or custom.get("accession") or ""
        ).strip()
        if not accession:
            return []

        matches = [e for e in self._entries if str(e.get("accession", "")).strip() == accession]
        series_uid = custom.get("series_uid") or custom.get("seriesUid")
        series_number = custom.get("series_number") or custom.get("seriesNumber")
        if series_uid:
            return [e for e in matches if e.get("series_uid") == str(series_uid)]
        if series_number:
            return [e for e in matches if e.get("series_number") == int(series_number)]
        return matches

    def add_entry(
        self, custom: dict[str, Any] | None = None, scheduled_at: datetime | None = None
    ) -> dict[str, Any] | None:
        """Add an order to the active MWL list, or update the entry with the same accession number.

        An updated entry keeps its study and series UIDs, and its images unless the modality changes.
        """
        now = datetime.now()
        replaced = self._find_ordered_entries(custom)
        template_series = None
        if replaced:
            previous = replaced[0]
            custom = dict(custom or {})
            if not (custom.get("studyUid") or custom.get("study_uid")):
                custom["studyUid"] = previous["study_uid"]
            if self.resolve_modality(custom.get("modality") or previous["modality"]) == previous["modality"]:
                template_series = previous.get("template_series")

        entry_record = self.build_study_series_record(
            custom=custom,
            scheduled_at=scheduled_at,
            enforce_us_gender=True,
            template_series=template_series,
        )
        if entry_record is None:
            return None

        if replaced:
            previous = replaced[0]
            if entry_record["study_uid"] == previous["study_uid"]:
                if not (custom.get("series_uid") or custom.get("seriesUid")):
                    entry_record["series_uid"] = previous["series_uid"]
            if template_series is not None:
                if not (custom.get("series_number") or custom.get("seriesNumber")):
                    entry_record["series_number"] = previous["series_number"]
                if not (custom.get("num_instances") or custom.get("numInstances")):
                    entry_record["num_instances"] = previous["num_instances"]
            position = next(i for i, e in enumerate(self._entries) if e is previous)
            stale = {id(e) for e in replaced}
            stale_keys = {(e.get("study_uid"), e.get("series_uid")) for e in replaced}
            self._entries[:] = [e for e in self._entries if id(e) not in stale]
            self._entries.insert(position, entry_record)
            self._synthea_entries[:] = [
                e for e in self._synthea_entries if (e.get("study_uid"), e.get("series_uid")) not in stale_keys
            ]
        else:
            self._entries.append(entry_record)
        self.purge_expired_entries(now)
        logger.info(
            "updated_mwl_entry" if replaced else "added_mwl_entry",
            patient_id=entry_record["patient_id"],
            accession=entry_record["accession"],
            modality=entry_record["modality"],
            study_uid=entry_record["study_uid"],
            series_uid=entry_record["series_uid"],
            num_instances=entry_record["num_instances"],
        )
        return entry_record

    def seed_initial_entries(self, count: int = 10) -> list[dict[str, Any]]:
        """Populate initial MWL entries spread across the active window."""
        now = datetime.now()
        window_hr = self.config.mwl_window_hr
        seeded: list[dict[str, Any]] = []
        max_attempts = max(count * 10, 50)
        attempts = 0

        while len(seeded) < count and attempts < max_attempts:
            attempts += 1
            idx = len(seeded)
            # Spread times backwards across the window
            offset_hours = (window_hr / max(count, 1)) * idx
            sched_time = now - timedelta(hours=offset_hours)
            record = self.add_entry(scheduled_at=sched_time)
            if record is not None:
                seeded.append(record)
            elif not self.template_modalities and not self.dicom_templates:
                break

        logger.info("seeded_mwl_entries", count=len(seeded), window_hr=window_hr)
        return seeded

    def list_entries(self) -> list[dict[str, Any]]:
        """Get all current active MWL entries within the window."""
        self.purge_expired_entries()
        return [
            {
                "patient_id": e["patient_id"],
                "patient_name": e["patient_name"],
                "accession": e["accession"],
                "modality": e["modality"],
                "study_uid": e["study_uid"],
                "study_description": e.get("study_description"),
                "series_uid": e.get("series_uid", ""),
                "series_number": e.get("series_number", 1),
                "series_description": e.get("series_description", ""),
                "referring_physician": e.get("referring_physician"),
                "performing_physician": e.get("performing_physician"),
                "reading_physician": e.get("reading_physician"),
                "institution_name": e.get("institution_name"),
                "num_instances": e.get("num_instances", self.config.min_slices),
                "created_at": e["created_at"].isoformat(),
                "json_entry": e["json_entry"],
            }
            for e in self._entries
        ]

    def get_datasets(self) -> list[Dataset]:
        """Get the list of pydicom Dataset objects for active MWL entries."""
        self.purge_expired_entries()
        return [e["dataset"] for e in self._entries]

    @staticmethod
    def _matches_filter(val: Any, query: str | None) -> bool:
        """Helper to match DICOM attribute value against a query with wildcard and case insensitivity."""
        if not query or not str(query).strip() or str(query).strip() == "*":
            return True
        if val is None:
            return False
        q_str = str(query).strip()
        # Handle multivalued query separated by backslash (DICOM list of UIDs / values)
        if "\\" in q_str:
            parts = [p.strip() for p in q_str.split("\\") if p.strip()]
            return any(MwlGeneratorService._matches_filter(val, p) for p in parts)
        if isinstance(val, (list, tuple, set)):
            return any(MwlGeneratorService._matches_filter(item, q_str) for item in val)
        v_str = str(val).strip()
        if v_str == q_str:
            return True
        if "*" in q_str or "?" in q_str:
            import fnmatch

            return fnmatch.fnmatch(v_str.upper(), q_str.upper())
        return v_str.upper() == q_str.upper()

    @staticmethod
    def _matches_date_filter(val: Any, query: str | None) -> bool:
        """Match DICOM Date (DA) value against the exact date, wildcard, or DICOM range (YYYYMMDD-YYYYMMDD)."""
        if not query or not str(query).strip() or str(query).strip() == "*":
            return True
        if val is None:
            return False
        v_str = str(val).replace("-", "").strip()
        q_str = str(query).strip()
        if "-" in q_str and len(q_str) >= 8:
            parts = q_str.split("-", 1)
            start_d = parts[0].strip()
            end_d = parts[1].strip()
            if not v_str:
                return False
            if start_d and v_str < start_d:
                return False
            if end_d and v_str > end_d:
                return False
            return True
        return MwlGeneratorService._matches_filter(v_str, q_str.replace("-", ""))

    def get_all_study_series_entries(self) -> list[dict[str, Any]]:
        """Return combined active MWL entries and Synthea patient-study-series records, deduplicated."""
        self.purge_expired_entries()
        combined: list[dict[str, Any]] = []
        seen_keys: set[tuple[str, str]] = set()

        for e in self._entries:
            key = (str(e.get("study_uid", "")), str(e.get("series_uid", "")))
            if key not in seen_keys:
                seen_keys.add(key)
                combined.append(e)

        for e in self._synthea_entries:
            key = (str(e.get("study_uid", "")), str(e.get("series_uid", "")))
            if key not in seen_keys:
                seen_keys.add(key)
                combined.append(e)

        if self.synthea_utils is not None and getattr(self.synthea_utils, "_patient_bundles", None):
            for e in self.synthea_utils.get_patient_study_series_records():
                key = (str(e.get("study_uid", "")), str(e.get("series_uid", "")))
                if key not in seen_keys:
                    seen_keys.add(key)
                    combined.append(e)

        return combined

    def find_entries(
        self,
        study_uid: str | None = None,
        series_uid: str | None = None,
        patient_id: str | None = None,
        accession: str | None = None,
    ) -> list[dict[str, Any]]:
        """Find active MWL entries matching query keys."""
        self.purge_expired_entries()
        matched = []
        for e in self._entries:
            if study_uid and not self._matches_filter(e.get("study_uid"), study_uid):
                continue
            if series_uid and not self._matches_filter(e.get("series_uid"), series_uid):
                continue
            if patient_id and not self._matches_filter(e.get("patient_id"), patient_id):
                continue
            if accession and not self._matches_filter(e.get("accession"), accession):
                continue
            matched.append(e)
        return matched

    def find_study_series_entries(
        self,
        study_uid: str | None = None,
        series_uid: str | None = None,
        patient_id: str | None = None,
        patient_name: str | None = None,
        accession: str | None = None,
        modality: str | None = None,
        study_date: str | None = None,
        study_description: str | None = None,
        series_description: str | None = None,
        series_number: str | int | None = None,
    ) -> list[dict[str, Any]]:
        """Find study/series entries across active MWL and Synthea patient-study-series records."""
        all_entries = self.get_all_study_series_entries()
        matched: list[dict[str, Any]] = []
        for e in all_entries:
            if study_uid and not self._matches_filter(e.get("study_uid"), study_uid):
                continue
            if series_uid and not self._matches_filter(e.get("series_uid"), series_uid):
                continue
            if patient_id and not self._matches_filter(e.get("patient_id"), patient_id):
                continue
            if patient_name and not self._matches_filter(e.get("patient_name"), patient_name):
                continue
            if accession and not self._matches_filter(e.get("accession"), accession):
                continue
            if modality and not self._matches_filter(e.get("modality"), modality):
                continue
            if study_date:
                json_e = e.get("json_entry", {})
                sps_seq = json_e.get("00400100", {}).get("Value", [{}])[0]
                e_date = e.get("study_date") or sps_seq.get("00400002", {}).get("Value", [""])[0]
                if not self._matches_date_filter(e_date, study_date):
                    continue
            if study_description and not self._matches_filter(e.get("study_description"), study_description):
                continue
            if series_description and not self._matches_filter(e.get("series_description"), series_description):
                continue
            if series_number is not None and str(series_number).strip() != "":
                if not self._matches_filter(e.get("series_number"), str(series_number)):
                    continue
            matched.append(e)
        return matched

    @staticmethod
    def _populate_patient_demographics(
        ds: Dataset,
        entry: dict[str, Any],
        json_e: dict[str, Any] | None = None,
    ) -> None:
        """Populate patient demographic attributes (Name, ID, BirthDate, Sex) on a Dataset."""
        if json_e is None:
            json_e = entry.get("json_entry", {})

        ds.PatientName = entry.get("patient_name", "")
        ds.PatientID = entry.get("patient_id", "")

        dob = entry.get("patient_birth_date") or entry.get("dob")
        if not dob and "00100030" in json_e and json_e["00100030"].get("Value"):
            dob = json_e["00100030"]["Value"][0]
        if dob is not None:
            ds.PatientBirthDate = str(dob)

        sex = entry.get("patient_sex") or entry.get("sex")
        if not sex and "00100040" in json_e and json_e["00100040"].get("Value"):
            sex = json_e["00100040"]["Value"][0]
        if sex is not None:
            ds.PatientSex = str(sex)

    @staticmethod
    def to_patient_cfind_dataset(
        entry: dict[str, Any],
        related_entries: list[dict[str, Any]] | None = None,
    ) -> Dataset:
        """Convert patient/study/series entry record(s) into a DICOM Patient Level C-FIND response Dataset."""
        ds = Dataset()
        json_e = entry.get("json_entry", {})

        ds.SpecificCharacterSet = "ISO_IR 192"
        ds.QueryRetrieveLevel = "PATIENT"
        MwlGeneratorService._populate_patient_demographics(ds, entry, json_e)

        entries_for_patient = related_entries if related_entries else [entry]
        distinct_studies = {str(e.get("study_uid", "")) for e in entries_for_patient if e.get("study_uid")}
        distinct_series = {
            (str(e.get("study_uid", "")), str(e.get("series_uid", "")))
            for e in entries_for_patient
            if e.get("series_uid") or e.get("study_uid")
        }
        total_instances = sum(int(e.get("num_instances") or 1) for e in entries_for_patient)

        ds.NumberOfPatientRelatedStudies = max(1, len(distinct_studies))
        ds.NumberOfPatientRelatedSeries = max(1, len(distinct_series))
        ds.NumberOfPatientRelatedInstances = max(1, total_instances)
        return ds

    @staticmethod
    def to_study_cfind_dataset(
        entry: dict[str, Any],
        related_series_entries: list[dict[str, Any]] | None = None,
    ) -> Dataset:
        """Convert MWL/study entry record into a DICOM Study Root C-FIND (STUDY Level) response Dataset."""
        ds = Dataset()
        json_e = entry.get("json_entry", {})

        ds.QueryRetrieveLevel = "STUDY"
        MwlGeneratorService._populate_patient_demographics(ds, entry, json_e)

        ds.StudyInstanceUID = entry.get("study_uid", "")
        ds.AccessionNumber = entry.get("accession", "")

        # Institution and Physician names
        inst_name = entry.get("institution_name") or json_e.get("00080080", {}).get("Value", [""])[0]
        if inst_name:
            ds.InstitutionName = inst_name

        ref_phys = entry.get("referring_physician")
        if not ref_phys and "00080090" in json_e and json_e["00080090"].get("Value"):
            ref_raw = json_e["00080090"]["Value"][0]
            ref_phys = ref_raw.get("Alphabetic", "") if isinstance(ref_raw, dict) else ref_raw
        if ref_phys:
            ds.ReferringPhysicianName = ref_phys

        MwlGeneratorService.set_perf_phys(ds, entry, json_e)

        read_phys = entry.get("reading_physician")
        if not read_phys and "00081060" in json_e and json_e["00081060"].get("Value"):
            read_raw = json_e["00081060"]["Value"][0]
            read_phys = read_raw.get("Alphabetic", "") if isinstance(read_raw, dict) else read_raw
        if read_phys:
            ds.NameOfPhysiciansReadingStudy = read_phys

        # Study Date & Time from SPS sequence or entry fields
        sps_seq = json_e.get("00400100", {}).get("Value", [{}])[0]
        ds.StudyDate = sps_seq.get("00400002", {}).get("Value", [""])[0] or entry.get("study_date", "")
        ds.StudyTime = sps_seq.get("00400003", {}).get("Value", [""])[0] or entry.get("study_time", "")

        study_desc = entry.get("study_description")
        if study_desc is None and "00081030" in json_e and json_e["00081030"].get("Value"):
            val = json_e["00081030"]["Value"][0]
            study_desc = val if val else None
        if study_desc:
            ds.StudyDescription = study_desc
        elif study_desc == "":
            ds.StudyDescription = ""

        modality = entry.get("modality", "CT")
        if related_series_entries and len(related_series_entries) > 1:
            mods: list[str] = []
            for rel in related_series_entries:
                m = str(rel.get("modality", "")).strip()
                if m and m not in mods:
                    mods.append(m)
            ds.ModalitiesInStudy = mods if len(mods) > 1 else (mods[0] if mods else modality)
            ds.Modality = modality
            ds.NumberOfStudyRelatedSeries = len(related_series_entries)
            ds.NumberOfStudyRelatedInstances = sum(int(r.get("num_instances") or 8) for r in related_series_entries)
        else:
            ds.ModalitiesInStudy = modality
            ds.Modality = modality
            ds.NumberOfStudyRelatedSeries = 1
            ds.NumberOfStudyRelatedInstances = int(entry.get("num_instances") or 8)

        # Include Series-level attributes so clients requesting Series fields at Study level get full info
        ds.SeriesInstanceUID = entry.get("series_uid", "")
        ds.SeriesNumber = int(entry.get("series_number") or 1)
        ds.SeriesDescription = entry.get("series_description") or f"{modality} Series"
        ds.NumberOfSeriesRelatedInstances = int(entry.get("num_instances") or 8)

        return ds

    @staticmethod
    def to_series_cfind_dataset(entry: dict[str, Any]) -> Dataset:
        """Convert MWL entry record into a DICOM Study Root C-FIND (SERIES Level) response Dataset."""
        ds = Dataset()
        json_e = entry.get("json_entry", {})

        ds.QueryRetrieveLevel = "SERIES"
        ds.PatientName = entry.get("patient_name", "")
        ds.PatientID = entry.get("patient_id", "")
        ds.StudyInstanceUID = entry.get("study_uid", "")
        ds.SeriesInstanceUID = entry.get("series_uid", "")
        modality = entry.get("modality", "CT")
        ds.Modality = modality
        ds.SeriesNumber = int(entry.get("series_number") or 1)
        ds.SeriesDescription = entry.get("series_description") or f"{modality} Series"
        ds.NumberOfSeriesRelatedInstances = int(entry.get("num_instances") or 8)

        # Institution and Performing Physician
        inst_name = entry.get("institution_name") or json_e.get("00080080", {}).get("Value", [""])[0]
        if inst_name:
            ds.InstitutionName = inst_name

        MwlGeneratorService.set_perf_phys(ds, entry, json_e)

        ds.AccessionNumber = entry.get("accession", "")
        sps_seq = json_e.get("00400100", {}).get("Value", [{}])[0]
        s_date = (
            sps_seq.get("00400002", {}).get("Value", [""])[0]
            or entry.get("series_date")
            or entry.get("study_date")
            or ""
        )
        s_time = (
            sps_seq.get("00400003", {}).get("Value", [""])[0]
            or entry.get("series_time")
            or entry.get("study_time")
            or ""
        )
        if s_date:
            ds.StudyDate = s_date
            ds.SeriesDate = s_date
        if s_time:
            ds.StudyTime = s_time
            ds.SeriesTime = s_time

        pr_date = entry.get("presentation_creation_date") or json_e.get("00700082", {}).get("Value", [""])[0]
        pr_time = entry.get("presentation_creation_time") or json_e.get("00700083", {}).get("Value", [""])[0]
        if not pr_date and (modality == "PR" or entry.get("presentation_creation_date")):
            pr_date = s_date
        if not pr_time and (modality == "PR" or entry.get("presentation_creation_time")):
            pr_time = s_time

        if pr_date:
            ds.PresentationCreationDate = pr_date
        if pr_time:
            ds.PresentationCreationTime = pr_time

        return ds

    @staticmethod
    def to_image_cfind_datasets(entry: dict[str, Any]) -> list[Dataset]:
        """Convert MWL entry record into DICOM Study Root C-FIND (IMAGE Level) response Datasets."""
        num_instances = int(entry.get("num_instances") or 8)
        modality = entry.get("modality", "CT")
        study_uid = entry.get("study_uid", "")
        series_uid = entry.get("series_uid") or generate_series_uid(study_uid, entry.get("series_number") or 1)
        template_series = entry.get("template_series")
        template_ds = entry.get("template_dataset")
        sop_class_uid = (
            getattr(template_series, "sop_class_uid", None)
            or getattr(template_ds, "SOPClassUID", None)
            or CTImageStorage
        )
        datasets = []
        for i in range(1, num_instances + 1):
            ds = Dataset()
            ds.QueryRetrieveLevel = "IMAGE"
            ds.PatientName = entry.get("patient_name", "")
            ds.PatientID = entry.get("patient_id", "")
            ds.StudyInstanceUID = study_uid
            ds.SeriesInstanceUID = series_uid
            ds.SOPInstanceUID = generate_sop_instance_uid(series_uid, i)
            ds.SOPClassUID = sop_class_uid
            ds.InstanceNumber = i
            ds.Modality = modality
            ds.SeriesNumber = int(entry.get("series_number") or 1)
            ds.NumberOfSeriesRelatedInstances = num_instances
            datasets.append(ds)
        return datasets

    def get_status(self) -> dict[str, Any]:
        """Get the current MWL generator service status and configuration."""

        self.purge_expired_entries()
        now = datetime.now()
        current_rate = self.get_current_rate_per_hr(now)
        is_biz_hrs = 9 <= now.hour < 17

        mode = str(getattr(self.config, "generator_mode", "internal")).strip().lower()
        res: dict[str, Any] = {
            "active_entries_count": len(self._entries),
            "window_hr": self.config.mwl_window_hr,
            "base_rate_per_hr": float(self.config.mwl_rate_per_hr),
            "current_rate_per_hr": current_rate,
            "is_business_hours": is_biz_hrs,
            "template_modalities": self.get_template_modalities(),
            "is_auto_generating": self._is_auto_generating,
            "generator_mode": mode,
        }
        if mode == "fhir":
            res["fhir_plugin_url"] = self.config.fhir_plugin_url
            res["fhir_queue_depth"] = len(self._fhir_bundle_queue)
            res["is_exhausted"] = self._fhir_is_exhausted
        return res

    async def trigger_generation(self) -> dict[str, Any] | None:
        """Trigger immediate generation of a single study (FHIR or synthetic/internal)."""
        is_fhir_mode = str(getattr(self.config, "generator_mode", "internal")).strip().lower() == "fhir"
        if is_fhir_mode:
            return await self._generate_one_fhir_study()
        return self.add_entry()

    async def _auto_generation_loop(self) -> None:
        """Async background task that generates MWL entries according to the current rate."""
        logger.info("mwl_auto_generation_loop_started", generator_mode=self.config.generator_mode)
        try:
            while self._is_auto_generating:
                now = datetime.now()
                rate_per_hr = self.get_current_rate_per_hr(now)
                # Interval in seconds: 3600 / rate_per_hr
                interval = 3600.0 / max(rate_per_hr, 0.01)

                is_fhir_mode = str(getattr(self.config, "generator_mode", "internal")).strip().lower() == "fhir"

                rec = None
                if is_fhir_mode:
                    rec = await self._generate_one_fhir_study()
                else:
                    rec = self.add_entry()

                # If in FHIR mode and no study was generated (e.g. empty queue or ID mismatch),
                # use a short backoff (e.g. 5 seconds) so we don't stall for hours before checking again.
                if is_fhir_mode and rec is None:
                    sleep_time = min(interval, 5.0)
                else:
                    sleep_time = interval

                # Responsive interruptible sleep for sleep_time seconds
                remaining = sleep_time
                while remaining > 0 and self._is_auto_generating:
                    step = min(remaining, 1.0)
                    await asyncio.sleep(step)
                    remaining -= step
        except asyncio.CancelledError:
            logger.info("mwl_auto_generation_loop_cancelled")
        except Exception as exc:
            logger.error("mwl_auto_generation_loop_error", error=str(exc))
        finally:
            self._is_auto_generating = False

    def _schedule_auto_gen_task(self, loop: asyncio.AbstractEventLoop) -> None:
        """Schedule or reschedule the auto-generation task on the provided event loop."""
        if self._auto_gen_task and not self._auto_gen_task.done():
            self._auto_gen_task.cancel()
        self._auto_gen_task = loop.create_task(self._auto_generation_loop())

    def start_auto_generation(self) -> dict[str, Any]:
        """Start the background MWL entry creation loop."""
        if self._is_auto_generating and self._auto_gen_task and not self._auto_gen_task.done():
            return self.get_status()

        self._is_auto_generating = True
        loop = None
        try:
            loop = asyncio.get_running_loop()
            if self._loop is None:
                self._loop = loop
        except RuntimeError:
            if self._loop and self._loop.is_running():
                loop = self._loop

        if loop and loop.is_running():
            try:
                curr_loop = asyncio.get_running_loop()
                if curr_loop is loop:
                    self._schedule_auto_gen_task(loop)
                else:
                    loop.call_soon_threadsafe(self._schedule_auto_gen_task, loop)
            except RuntimeError:
                loop.call_soon_threadsafe(self._schedule_auto_gen_task, loop)
        else:
            logger.warning("no_running_event_loop_for_mwl_auto_generation")

        return self.get_status()

    def stop_auto_generation(self) -> dict[str, Any]:
        """Stop the background MWL entry creation loop."""
        self._is_auto_generating = False
        task = self._auto_gen_task
        if task and not task.done():
            loop = None
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                if self._loop and self._loop.is_running():
                    loop = self._loop

            if loop and loop.is_running():
                try:
                    curr_loop = asyncio.get_running_loop()
                    if curr_loop is loop:
                        task.cancel()
                    else:
                        loop.call_soon_threadsafe(task.cancel, None)
                except RuntimeError:
                    loop.call_soon_threadsafe(task.cancel, None)
            else:
                task.cancel()
            self._auto_gen_task = None
        return self.get_status()
