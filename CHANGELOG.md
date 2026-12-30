# Changelog

All notable changes to `dicom-py-mock-server` will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

> [!NOTE]
> **Source-Code Release Distribution**: Releases of `dicom-py-mock-server` are distributed strictly as source-code releases. No binary compilation or wheel build pipeline is required.

## [0.6.0] - 2026-12-30

This release completes the fixes from the API code review. Several requests that used to be answered with a substitute or silently accepted are now refused. Read **Changed** before upgrading.

### Added
- **`GOSMART_MS_SCP_HOST` (#71)**: Address of the DICOM listener. The default, `0.0.0.0`, is unchanged behavior.
- **`GOSMART_MS_CORS_ORIGINS` (#71)**: Browser origins allowed to call the HTTP API. The default is `*`.

### Changed
- **Modality Rules (#68)**: REST, HL7, FHIR, and MCP share one set of rules. An order whose modality has no template, or cannot be determined, is refused. No other modality's images are substituted, and HL7 and FHIR no longer default to CT. `PET` means `PT`, and `XR` means `DX` or `CR`.
- **Repeated Orders (#67)**: An order with the accession number of an active entry updates it instead of adding another.
- **FHIR Order Status (#67)**: Only `active` orders are scheduled. `on-hold` and `completed` remove the order from the worklist.
- **DICOMweb Errors (#66)**: Unsupported transfer syntaxes and image formats return 406, missing frames 404, and undecodable pixels 500. `/rendered` follows the `Accept` header. QIDO-RS applies filters it used to ignore, and names unsupported ones in a `Warning` header.
- **MCP Input (#69)**: `update_config` refuses invalid values. Malformed messages and JSON-RPC batches get an error.
- **CORS Credentials (#71)**: Credentials are allowed only for origins that are named.
- **Synthea (#68)**: Every modality that has a template is loaded, including MR.
- **SOP Classes (#70)**: Generated files have the SOP class of their modality instead of CT.
- **MCP SSE Path (#70)**: `MCP_SSE_PATH` now takes effect, and `FHIR_ENABLED=false` returns 403.
- **Documentation**: The site is configured by `docs/zensical/zensical.toml`, replacing `docs/mkdocs/mkdocs.yml`. The security document now states that the server stores whatever it receives and must not be made available on a public network.

### Fixed
- **Auto-Push (#71)**: Resumes when the DICOM listener is started again. A port in use is explained.
- **Raw Generation (#70)**: `image_number`, `stress`, and `include_slice_overlay` are used.
- **Robustness (#67, #69)**: A non-Latin HL7 control ID no longer causes a 500, a bad template file no longer stops startup, and storing and moving images no longer block other requests.
- **Traceability (#72)**: The design documents cite tests that exist, and CI checks it.

## [0.5.0] - 2026-12-30

This release fixes how images are stored, converted, and retrieved, and rejects orders that were previously accepted by mistake. Read **Changed** before upgrading.

### Added
- **C-STORE Audit Files (#56)**: Every C-STORE association now writes a CSV file to `GOSMART_MS_CSV_PATH` (default `./csv`), with one row per image: `Accepted`, `Rejected`, `No Connection`, or `Dropped`. This covers incoming C-STORE, C-MOVE, C-GET, direct moves, and auto-push. The files contain patient names and IDs, and nothing deletes old ones. If auto-push cannot reach its target, every retry writes a file. Set `GOSMART_MS_CSV_PATH` to empty to turn auditing off.
- **`GOSMART_MS_GENERATE_UNKNOWN_STUDIES` (#53)**: Set to `false` so that DICOM requests for unknown studies match nothing. The default, `true`, still generates a mock study.

### Changed
- **HL7 Orders (#54)**: Only `ORM^O01`, `OMG^O19`, and `OMI^O23` messages with an `ORC-1` of `NW`, `SN`, `XO`, `CA`, `OC`, `DC`, or empty are accepted. Other messages get an `AR` acknowledgement, or HTTP 422 from `/api/v1/hl7/simulate`, and create no worklist entry.
- **FHIR Orders (#54)**: Orders that do not identify a patient, or whose patient reference is not in the bundle, are rejected. They were previously assigned to the first patient or a random one.
- **C-FIND Results (#53)**: C-FIND now lists every study in the storage folder, as QIDO-RS already did. Files left from earlier runs will appear. An unknown series or instance of a known study now matches nothing.
- **Instance Count Limit (#52)**: Requests for more than 1024 instances return HTTP 422.
- **STOW-RS Multipart Parsing (#51)**: Multipart boundaries must be on their own line, as RFC 2046 requires.

### Fixed
- **Stored Study Retrieval (#53)**: C-FIND, C-MOVE, C-GET, `/api/v1/move`, and the MCP `move_study` tool return the studies received by C-STORE or STOW-RS, including after a restart. They previously returned generated mock images. Patients with both stored and worklist studies now get both.
- **Received Images (#51)**: STOW-RS no longer removes bytes from the end of uploaded images. C-STORE returns `0x0110` when a file cannot be saved, instead of success.
- **Image Integrity (#52)**: Requesting metadata, a limited number of instances, or a JPEG conversion no longer changes or shortens the images returned by later requests. A limit on a series now applies to that series.
- **Color and High Bit Depth Images (#52)**: Color images, including multi-frame, render and convert to JPEG correctly. Signed images and images wider than 12 bits no longer wrap around when converted.
- **MCP Worklist Tools (#55)**: `get_mwl_status`, `start_mwl_auto_generation`, and `stop_mwl_auto_generation` no longer fail on every call. `generate_mwl_entry` returns a clear message when no entry can be created.

## [0.4.2] - 2026-12-30

### Security
- **STOW-RS UID Validation (#50)**: Instances whose Study, Series, or SOP Instance UID is not a valid DICOM UID (dot-separated digits, at most 64 characters) are now rejected with `FailureReason = 0x0110`. Previously a crafted UID could write a `.dcm` file outside the `received` directory. Updating is recommended for any server reachable from a network.
- **Dependency Updates**: Updated `filelock` to 4.7.0 and `tornado` to 6.6.2 to fix known vulnerabilities.

### Added
- **FHIR-Driven Worklist Generation**: `GOSMART_MS_WML_GENERATOR_MODE=fhir` generates MWL and C-FIND entries from a peer FHIR plugin service instead of synthetic patients. Configured with `GOSMART_MS_FHIR_PLUGIN_URL`, `GOSMART_MS_FHIR_PATIENT_COUNT`, and `GOSMART_MS_FHIR_PATIENT_ID_SYSTEM`. Includes the `start-fhir.sh` and `start-fhir.ps1` launch scripts.
- **DIMSE C-GET**: Added C-GET support for the Patient Root and Study Root models.

### Changed
- **Default DICOM Listener**: The default AE title is now `GOSMART_MOCK` (was `GOSMART_SCP`) and the default port is now `11114` (was `11112`). Update clients that rely on the old defaults, or set `GOSMART_MS_SCP_AE_TITLE` and `GOSMART_MS_SCP_PORT`.
- **Synthea Identifiers**: Generated accession numbers and fallback patient IDs for Synthea data no longer include the `GSH-` prefix.
- **Documentation**: Moved the user guide and conformance statement to a Zensical site under `docs/mkdocs`.
- **CI**: Unit tests run on Linux with Python 3.13 and 3.14. `pip-audit` temporarily ignores Pillow `CVE-2026-137940`, which has no fixed release yet (#48).

### Fixed
- **Auto-Push**: Generated studies are no longer skipped. A study that fails to send stays in the queue and is retried.
- **Version Reporting**: `/health`, the OpenAPI document, and the MCP server info now report the release version. They previously reported 0.3.5.

## [0.4.1] - 2026-10-21

### Added
- **HAPI FHIR Bulk Loading Ingestion Mode (`util/synthea_loader.py`)**:
  - Added `--hapi-fhir` / `--hapi_fhir` CLI flag to support directly streaming Synthea-generated FHIR R4 JSON bundles into standard HAPI FHIR servers.
  - Implemented automatic endpoint resolution (`resolve_hapi_fhir_base_url()`) that checks `/metadata` and `/fhir/metadata` to auto-detect and normalize server base URLs (e.g. resolving `http://10.200.0.103:8087` to `http://10.200.0.103:8087/fhir`).
  - Added sequential individual transaction/batch bundle posting with `Content-Type: application/fhir+json` adhering to the HL7 FHIR REST specification.
  - Enforced strict prerequisite loading sequence ensuring hospital (`hospitalInformation*.json`) and practitioner (`practitionerInformation*.json`) bundles are posted and resolved before patient bundles.
  - Added support for `HAPI_FHIR_URL` environment variable.
  - Configured 300-second request timeouts to safely ingest multi-megabyte Synthea patient bundles without transport timeouts.
- **Dedicated Shell Wrapper for HAPI FHIR (`hapi_fhir_loader.sh`)**:
  - Added executable wrapper script configured to bulk load Synthea bundles directly into a HAPI FHIR server (`http://10.200.0.103:8087/fhir` by default).
  - Includes `--help` usage documentation, folder override, and passthrough CLI arguments.
- **Expanded Test Suite (`tests/test_synthea_loader.py`)**:
  - Added 5 new unit and integration tests covering `--hapi-fhir` CLI argument parsing, base URL auto-resolution, individual bundle posting with FHIR headers, non-200 HTTP error handling, and server unreachable reporting (increasing test suite to 194 passing tests).

### Changed
- **Synthea Mock Server Launcher (`synthea_loader.sh`)**:
  - Updated default Synthea search directory from `../../synthea/output/fhir` to `../synthea/output/fhir`.
  - Added structured usage documentation (`-h`, `--help`), positional directory override, and passthrough argument forwarding.
- **Synthea Loader Lazy In-Process TestClient Import**:
  - Deferred importing `dicom_py_mock_server.main.app` until `TestClient` fallback is required, providing instant startup for HAPI FHIR operations without unnecessary template scanning or memory allocation.
- **System Architecture & Design Diagrams**:
  - Updated `docs/design/Overall-System.drawio` and exported diagram `docs/design/Overall-System.png` to clarify FHIR ServiceRequest order ingestion and DICOM implementations.
- **Documentation & References**:
  - Updated `README.md` and `docs/articles/synthea_fhir_and_HL7_integration.md` with usage examples and workflows for `hapi_fhir_loader.sh` and `--hapi-fhir`.
  - Updated System Design Specification (`docs/design/gsms_010_system_design_specification.md`) and Verification & Validation Plan (`docs/design/gsms_030_verification_and_validation_plan.md`).

## [0.4.0] - 2026-10-19

### Added
- **Synthea FHIR R4 Ingestion & Multi-Protocol Query Subsystem**:
  - **Batch Bundle Ingestion (`POST /api/v1/synthea/load`)**:
    - Validates and ingests raw JSON arrays of Synthea FHIR R4 Bundles.
    - Implemented a two-pass ingestion strategy: Pass 1 ingests and caches prerequisite hospital (`Organization`) and practitioner (`Practitioner`) bundles; Pass 2 validates prerequisite residency before processing patient bundles (`Patient` + `ImagingStudy`), emitting clear prerequisite diagnostic error messages if missing.
    - Emits structured warnings when encountering patient bundles without supported imaging modalities.
    - Automatically maps patient demographics, encounters, diagnostic reports, procedures, and imaging studies into active DICOM Modality Worklist (MWL) entries.
    - Ingests and registers hierarchical DICOM models (`PatientModel`, `StudyModel`, `SeriesModel`, and Patient-Study-Series records) and synthesizes on-disk Part-10 DICOM instances via `DicomGeneratorService`.
    - Returns an array of parsed `FhirBundle` JSON objects.
  - **Memory-Resident Synthea Resource Query Endpoints**:
    - `GET /api/v1/synthea/practitioner`: Retrieves cached practitioner resources.
    - `GET /api/v1/synthea/hospitals` (with `/api/v1/hospitals` alias): Retrieves cached hospital/organization resources.
    - `GET /api/v1/synthea/patient-bundle?patient-id=<value>`: Retrieves full cached FHIR bundle for a given patient identifier.
    - `GET /api/v1/synthea/patients`: Lists all registered `PatientModel` records.
    - `GET /api/v1/synthea/studies`: Lists all registered `StudyModel` records with study-level attributes and modality mapping.
    - `GET /api/v1/synthea/series`: Lists all registered `SeriesModel` records with series numbers, descriptions, and instance counts.
  - **Full DICOM C-FIND & DICOMweb Query Interoperability**:
    - Registered Patient-Study-Series records in `MwlGeneratorService` allow all loaded Synthea studies and series (including male `US` echocardiography studies) to be queried via DICOM C-FIND across `PATIENT`, `STUDY`, `SERIES`, and `IMAGE` levels.
    - Exposed all loaded Synthea studies and series to DICOMweb QIDO-RS (`/dicomweb/studies`, `/dicomweb/series`, `/dicomweb/instances`), WADO-RS (`/metadata`, `/rendered`), and WADO-URI services.
    - Extended `MwlGeneratorService.to_patient_cfind_dataset()` to populate patient-level aggregate tags `(0020,1200) NumberOfPatientRelatedStudies`, `(0020,1202) NumberOfPatientRelatedSeries`, and `(0020,1204) NumberOfPatientRelatedInstances`.
    - Extended `MwlGeneratorService.to_study_cfind_dataset()` to dynamically derive multi-modality `ModalitiesInStudy` lists, `NumberOfStudyRelatedSeries`, and `NumberOfStudyRelatedInstances` across multiple series in a study.
  - **Synthea FHIR Loader CLI Utility (`util/synthea_loader.py` & `synthea_loader.sh`)**:
    - Created developer CLI tool to scan a local Synthea output directory (`--folder`, default `tests/synthea/fhir`).
    - Automatically discovers and sorts hospital and practitioner prerequisite bundles before ingesting patient bundles.
    - Supports sending chunks of patient bundles to a live mock server (`--url http://127.0.0.1:8000`, `--chunk-size 25`) or falling back to an in-process Starlette `TestClient` application.
    - Provides a bash wrapper `synthea_loader.sh` for easy one-step invocation.
  - **Sample Synthea Data & Interactive Exploration Notebooks**:
    - Added 25 Synthea FHIR patient bundles and hospital/practitioner test fixtures under `tests/synthea/fhir`.
    - Added `notebooks/01_dicom_mock_server_quickstart.ipynb` and `notebooks/02_synthea_explorations.ipynb` covering quickstart workflows, Synthea FHIR navigation, DICOM generation, and search queries.
- **Official HL7 `fhir.resources` Integration**:
  - Integrated `fhir-resources>=8.3.0` dependency for strongly typed HL7 FHIR R4B resource modeling and serialization.
  - Refactored `src/dicom_py_mock_server/models/fhir_models.py` and `fhir_parser.py` to leverage native Pydantic types (`Bundle`, `Patient`, `ServiceRequest`, `Practitioner`, `Organization`, `ImagingStudy`).
- **Template Transfer Syntax & Modality Support**:
  - Added sample DICOM template series under `templates/sample_cr` (Computed Radiography) and `templates/sample_us` (Ultrasound).
  - Preserved native template Transfer Syntax UIDs (including CR `ExplicitVRLittleEndian` and US Multi-frame `JPEGBaselineProcess1`) in non-synthetic template mode without unnecessary trans-conversion.
  - Updated SCU C-MOVE and C-STORE association negotiation in `ScpService` to propose each dataset's originally encoded Transfer Syntax UID.

### Changed
- **Requirements & Design Documentation**:
  - Updated Software Requirements Specification (`docs/design/gsms_000_software_requirements_spec.md`) with functional requirements `REQ-FUN-040` (Synthea FHIR R4 Bundle Ingestion & Generation) and `REQ-FUN-041` (Synthea Memory-Resident Query Endpoints).
  - Updated System Design Specification (`docs/design/gsms_010_system_design_specification.md`) with Section 3.14 (Synthea FHIR Subsystem).
  - Updated Requirements Traceability Matrix (`docs/design/gsms_040_traceability_matrix.md`) mapping `REQ-FUN-040` and `REQ-FUN-041` to unit and integration test suites.
  - Updated Verification & Validation Plan (`docs/design/gsms_030_verification_and_validation_plan.md`) to include Synthea loader and API verification procedures.
  - Updated DICOM Conformance Statement (`docs/dicom_conformance_statement.md`) to version 0.4.0 (revision 1.4.0).
  - Updated `README.md` with Synthea FHIR Loader instructions and exploration notebook documentation.

## [0.3.5] - 2026-10-02

### Added
- **Automated Study Push (Auto-Push) Engine (`/api/v1/scp/auto-push`)**:
  - Implemented automated periodic generation and push of complete DICOM studies (including all series, instances, and synthesized/template pixel frames) to a target Application Entity via DIMSE C-STORE.
  - Added dedicated REST endpoints:
    - `POST /api/v1/scp/auto-push`: Configures and starts auto-push delivery using the target AE schema.
    - `GET /api/v1/scp/auto-push`: Retrieves current auto-push status, target AE title, host, port, interval, and running state.
  - Added `AutoPushRequest` and `AutoPushResponse` models supporting camelCase fields (`intervalSec`, `targetAeTitle`, `targetHost`, `targetPort`) alongside aliases for snake_case and alternate field names (`interval_sec`, `target_ae_title`, `target_host`, `target_port`, `ae_title`, `aeTitle`, `destination`, `host`, `port`).
  - Added configuration parameters `auto_push_host` (`GOSMART_MS_AUTO_PUSH_HOST` / `AUTO_PUSH_HOST`, default `"127.0.0.1"`) and `auto_push_port` (`GOSMART_MS_AUTO_PUSH_PORT` / `AUTO_PUSH_PORT`, default `11113`).
  - Added `auto_push_host` and `auto_push_port` to `ScpStatusResponse` on `GET /api/v1/scp/status`.
  - Added `tests/rest-client/config.http` sample HTTP requests for direct IDE REST client interaction.
- **Model Context Protocol (MCP) Auto-Push Tool (`auto_push`)**:
  - Added `auto_push` MCP tool enabling AI agents to schedule periodic study pushes using queries like "auto push to {AE Title} every {interval} seconds".
  - Schema accepts `targetAeTitle`, `intervalSec`, optional `targetHost`, and optional `targetPort`. Setting `intervalSec: 0` disables auto-push.
  - Updated MCP `update_config` tool to dynamically configure `auto_push_host` and `auto_push_port` at runtime.

### Changed
- **Decoupled Background Worker Execution**:
  - Migrated the auto-push engine from an asyncio event-loop scheduled task to a dedicated background worker thread (`threading.Thread` with a `threading.Event` stop signal).
  - Eliminated event loop coupling issues when calling auto-push from FastAPI synchronous threadpool endpoints, Starlette `TestClient`, Uvicorn, or MCP stdio/SSE runners.
  - Provides instant cancellation and clean thread shutdown upon calling `stop_auto_push()`.
- **System Specifications & Documentation**:
  - Updated Software Requirements Specification (`docs/design/gsms_000_software_requirements_spec.md`) with `REQ-FUN-038` and `REQ-FUN-039`.
  - Updated System Design Specification (`docs/design/gsms_010_system_design_specification.md`) Sections 3.4.3 & 3.12.
  - Updated Requirements Traceability Matrix (`docs/design/gsms_040_traceability_matrix.md`) mapping `REQ-FUN-038` and `REQ-FUN-039` to integration tests.
  - Updated DICOM Conformance Statement (`docs/dicom_conformance_statement.md`) to version 0.3.5 (revision 1.3.0).

### Fixed
- **Security Vulnerability Remediation**: Upgraded `urllib3` to `2.8.0` to resolve known vulnerabilities (`PYSEC-2026-4175`, `PYSEC-2026-4176`, and `PYSEC-2026-4177`) and regenerated validated CycloneDX SBOM (`sbom.json`).
- **FastAPI Lifespan Startup**: Added missing `import asyncio` in `src/dicom_py_mock_server/main.py` required for lifespan event loop initialization.
- **Auto-Push Event Loop Warning**: Fixed `no_running_event_loop_for_dicom_auto_push` warning when posting to `/api/v1/scp/auto-push`.

## [0.3.4] - 2026-09-24

### Added
- **Model Context Protocol (MCP) Subsystem & Dynamic Configuration**:
  - **Dynamic Configuration Management (`get_config`, `update_config` / `set_config`)**:
    - Exposed inspection of current server settings and selective key retrieval via `get_config`.
    - Implemented dynamic runtime updates across all `AppConfig` parameters via `update_config` / `set_config`, propagating immediately into singleton services (`config`, `mwl_service.config`, `scp_service.ae_title`, `scp_service.port`, and logger root level).
  - **Clinical Scanning Order Generation (`generate_scanning_order`)**:
    - Added structured tool tailored for AI agents to schedule patient exams requiring `patient_name`, `patient_id`, `accession_number`, and `modality`.
    - Supported optional `study_description` phrase, birth date, sex, institution name, and physician demographics.
    - Seamlessly registers scheduled procedure steps into the active Modality Worklist (MWL) for modality simulation.
  - **Active Worklist Inspection & Order Purge**:
    - Added `get_worklist` (alias `list_mwl_entries`, `show_worklist`) to list active orders responding to natural queries like "show me current worklist".
    - Added `remove_accession_number` (alias `remove_mwl_entry`, `cancel_order`) to purge scheduled procedure orders by accession number responding to queries like "remove accession number <value>".
  - **Stdio Transport Runner**:
    - Added `src/dicom_py_mock_server/mcp_stdio.py` CLI runner for direct local stdio MCP transport integration with agent environments and IDE tools.
- **Docker & Container Port Mappings**:
  - Exposed HL7 v2 MLLP port `2575` in `Dockerfile` and `docker-compose.yaml` to ensure HL7 order ingestion is accessible in containerized deployments.
  - Updated container documentation and quick-start references.

### Changed
- **Design & Requirements Documentation**:
  - Updated Software Requirements Specification (`docs/design/gsms_000_software_requirements_spec.md`) with functional requirements `REQ-FUN-035` (dynamic config management), `REQ-FUN-036` (scanning order generation), and `REQ-FUN-037` (worklist inspection & purge).
  - Updated System Design Specification (`docs/design/gsms_010_system_design_specification.md`) with Section 3.12 (Model Context Protocol Subsystem).
  - Updated Traceability Matrix (`docs/design/gsms_040_traceability_matrix.md`) mapping requirements to verification test cases.
  - Cleaned up `README.md` redundancy and expanded MCP tool usage examples.

## [0.3.3] - 2026-09-11

### Added
- **Containerization & Docker Support**:
  - Added multi-stage `Dockerfile` based on `python:3.14-slim` using Astral `uv` for fast, reproducible dependency builds.
  - Added `docker-compose.yaml` (and `doccker-compose.yaml` symlink) with port mappings for Port 8000 (FastAPI / DICOMweb / MCP SSE) and Port 11112 (DICOM SCP: C-FIND, C-MOVE, C-STORE, MWL), persistence volume mounts, and automated container health checks.
  - Added `.dockerignore` to keep build context lean and fast.
  - Added `DOCKER_HUB.md` repository information overview page documentation with ready-to-run compose configurations.
  - Added `util/push_docker.sh` image tagging and registry deployment utility.
- **Configuration Enhancements**:
  - Added `HOST` and `PORT` environment variable aliases alongside `GOSMART_MS_HOST` and `GOSMART_MS_PORT` in `AppConfig`.
- **Startup Script Improvements**:
  - Updated `start.sh` with POSIX `exec` signal forwarding for graceful shutdown in Docker and command argument pass-through.
- **Documentation**:
  - Added Docker and Docker Compose execution guides and network port mapping details in `README.md`.

## [0.3.2] - 2026-09-11

### Added
- **DICOM Presentation State (PR) PresentationCreationDate & Time Support in QIDO-RS**:
  - Added support for `(0070,0082) PresentationCreationDate` (VR: `DA`) and `(0070,0083) PresentationCreationTime` (VR: `TM`) in QIDO-RS series responses (`GET /studies/{studyUID}/series` and `GET /series`).
  - Added support for `(0008,0021) SeriesDate` (VR: `DA`) and `(0008,0031) SeriesTime` (VR: `TM`) in QIDO-RS series search responses.
  - Implemented automatic fallback to `SeriesDate`/`SeriesTime` or `StudyDate`/`StudyTime` when `PresentationCreationDate`/`PresentationCreationTime` are omitted on `PR` datasets.
  - Added support for `includefield` query parameters (e.g. `includefield=00700082,00700083`, `includefield=PresentationCreationDate,PresentationCreationTime`, and `includefield=all`) in QIDO-RS series queries.
  - Updated `MwlGeneratorService.to_series_cfind_dataset()` and `DicomGeneratorService.sync_dicom_dates_and_times()` to populate and synchronize `PresentationCreationDate` and `PresentationCreationTime`.

## [0.3.1] - 2026-09-09

### Added
- **DICOMweb STOW-RS Storage Over the Web (PS 3.18)**:
  - Added REST endpoints for storing DICOM SOP instances: `POST /studies` and `POST /studies/{studyInstanceUID}` (with `/dicomweb/...` and `/api/v1/dicomweb/...` routing aliases).
  - Supported standard `multipart/related; type="application/dicom"` request payloads containing multiple DICOM Part 10 datasets, as well as direct raw `application/dicom` binary requests.
  - Implemented standard DICOM JSON response structure (`application/dicom+json`) with `ReferencedSOPSequence` (0008,1199) containing successful SOP Instance UIDs, SOP Class UIDs, and `RetrieveURL` (0008,1190) endpoints.
  - Added `FailedSOPSequence` (0008,1198) with DICOM failure status codes (e.g. `0111H` for duplicates or `0272H` for study UID conflicts).
  - Stored incoming Part 10 instances persistently on disk under `{received_dir}/{StudyInstanceUID}/{SeriesInstanceUID}/{SOPInstanceUID}.dcm`.
- **Configurable Duplicate SOP Handling Policies**:
  - Implemented configurable duplicate handling via `GOSMART_MS_STOW_DUPLICATE_HANDLING` (or `STOW_DUPLICATE_HANDLING`):
    - `REJECT` (default): Rejects duplicate SOP instance UIDs with HTTP 409 Conflict and failure status `0111H`.
    - `OVERWRITE`: Overwrites existing files on disk and replaces in-memory instances, returning HTTP 200 OK.
    - `IGNORE`: Retains original instance and returns HTTP 200 OK with `FailedSOPSequence` reporting `0111H` (Duplicate SOP Instance).
- **Cross-Protocol DIMSE & DICOMweb Integration for Stored Objects**:
  - Received STOW-RS instances are immediately discoverable via DIMSE C-FIND and retrievable via DIMSE C-MOVE / C-GET.
  - Received instances are queryable via QIDO-RS (`/studies`, `/series`, `/instances`) and retrievable via WADO-RS (`/studies/{study_uid}`, `/metadata`, `/instances/{sop_uid}`, `/rendered`).

### Fixed
- **Stored Disk Dataset & GSPS Presentation State Discovery in WADO-RS**:
  - Fixed `_get_stored_files()` in `DicomWebService` to scan both `storage_dir` (`./data/dicom_storage`) and `received_dir` (`./received`).
  - Fixed `get_study_datasets()` to merge disk-stored datasets with active MWL generator entries (deduplicating by `SOPInstanceUID`) instead of skipping disk search when MWL instances exist.
  - Resolved `404 Series not found` errors when retrieving WADO-RS series metadata (`/studies/{study_uid}/series/{series_uid}/metadata`) for stored Grayscale Softcopy Presentation State (GSPS / `PR`) objects on studies originated from MWL.
  - Preserved uncompressed transfer syntaxes for non-image objects (e.g. GSPS `PR`) during WADO-RS compressed transfer syntax negotiation, avoiding inappropriate pixel compression headers or tag injection.

## [0.3.0] - 2026-09-07

### Changed
- **Template Directory Structure Requirement (Breaking Change)**:
  - Standalone DICOM files directly located in the `templates/` root folder are no longer accepted and will raise a `ValueError` to prevent ambiguity.
  - Multi-slice templates must now be organized into dedicated subfolders per series/modality (e.g. `templates/sample_ct/`, `templates/sample_mr/`).

### Added
- **Multi-Slice CT & MR Template Loading**:
  - Added multi-slice DICOM template loading from dedicated subfolders under `templates/` (e.g. `templates/sample_ct/`, `templates/sample_mr/`).
  - Implemented strict folder structure validation: standalone files directly in `templates/` root are strictly rejected with `ValueError` to prevent ambiguity.
  - Implemented dynamic modality discovery from DICOM tag `(0008, 0060)` rather than directory names.
  - Enforced folder modality purity: subfolders containing datasets with mixed modalities raise a descriptive `ValueError`.
  - Added automatic non-image object exclusion: non-pixel objects, Presentation States (`PR`), Structured Reports (`SR`), and private raw objects (`XX_*`) are safely excluded from image slice series.
  - Added series grouping and deterministic slice sorting: DICOM instances within each template series are grouped by `SeriesInstanceUID` and sorted by `InstanceNumber`, `SliceLocation`, and image position `z` coordinate.
- **Template Study Description Preservation in Non-Synthetic Mode**:
  - In non-synthetic mode (`GOSMART_MS_SYNTHETIC_MODE=false`), preserved the original `StudyDescription` loaded from template datasets (such as `"dS Torso, T2W Tra, 3D MRCP, bTFE Cor, mDixon"` in `templates/sample_mr`) across Modality Worklist (MWL) entries (`json_entry`, `dataset`, `entry_record`), C-FIND query responses, and synthesized DICOM SOP instances (`create_instances_from_mwl`).
  - Prohibited swapping native template Study Descriptions with mockup/random descriptions from `MODALITY_STUDY_DESCRIPTIONS` when running in non-synthetic mode.
  - For templates lacking an original `StudyDescription` (e.g. `templates/sample_ct`), prevented injecting mockup study descriptions, keeping `StudyDescription` unset or empty as in the source template.
  - Supported explicit `custom["studyDescription"]` overrides in MWL requests while defaulting to the template dataset's native value.
  - In synthetic mode (`GOSMART_MS_SYNTHETIC_MODE=true`), maintained standard synthetic generation of modality-aligned study descriptions when omitted.
  - Enhanced multi-slice scanning across all slices in `MwlGeneratorService._load_templates` to capture any present `StudyDescription` into `TemplateSeriesDataset.study_description`.
  - Added `study_instance_uid` and `study_description` fields to `TemplateSeriesDataset.to_dict()`.
- **Synthetic Mode (`GOSMART_MS_SYNTHETIC_MODE`)**:
  - Implemented configurable synthetic mode via `GOSMART_MS_SYNTHETIC_MODE=true/false` (or alias `SYNTHETIC_MODE`, default `false`).
  - **Non-Synthetic Mode (`false`, default)**:
    - Delivers complete series with the exact slice count matching the selected template series.
    - Sequentially rotates through template series per modality in round-robin fashion for Modality Worklist (MWL) entries.
    - Preserves the Study Description originally present in the template dataset without swapping with mock up values.
    - Preserves native template slice pixel data and image geometry without burned-in annotations.
    - Only in synthetic mode (`synthetic_mode=true`) are patient demographics and slice indicators burned into the image pixels.
  - **Synthetic Mode (`true`)**:
    - Generates synthetic slice volumes conforming to `min_slices`/`max_slices` configuration (or custom count requests).
    - Rotates slices cyclically across the template series (`slice_index = (i - 1) % M`).
    - Generates modality-aligned synthetic study descriptions when omitted.
    - Compatible with high-throughput stress mode (`GOSMART_MS_STRESS=true`): computes and compresses frame 0 once and clones the compressed payload for all remaining instances.
- **Transfer Syntax Conversion Logging & Performance Optimizations**:
  - Added structured logging for transfer syntax conversions in `DicomGeneratorService.apply_transfer_syntax` and `create_instances_from_mwl`, explicitly reporting `original_transfer_syntax`, `ending_transfer_syntax`, `original_transfer_syntax_uid`, and `ending_transfer_syntax_uid`.
  - Added series-level lifecycle logging (`generating_template_series_instances`, `generated_template_series_instances`) reporting modality, total slices, transfer syntax transition, conversion necessity, and generation duration in seconds.
  - Added `transfer_syntax` and `transfer_syntax_uid` metadata attributes to `dicom_c_store_instance_pushed` events during C-MOVE SCP storage sub-operations.
  - Optimized template slice transcoding: eliminated redundant NumPy `pixel_array` decompression and byte buffer re-packing when slices do not require burned-in annotations, and streamlined uncompressed Little Endian byte transfers.
- **WADO-RS In-Memory Caching & Fast Metadata Extraction**:
  - Implemented an LRU in-memory study cache (`_study_cache`) in `DicomWebService` keyed on `(study_instance_uid, target_transfer_syntax, is_stress)` with a capacity of 50 studies.
  - Eliminated redundant series generation and pixel transcoding on repetitive WADO-RS instance, frame, and rendered view requests for the same study, dropping subsequent retrieval latencies from ~3.3 seconds to under 1 microsecond.
  - Optimized WADO-RS metadata extraction (`get_metadata`) to shallow-copy datasets with pixel tag filtering `(0x7FE0, 0x0010)` and `(0x7FE0, 0x0001)`, avoiding expensive deep copies and eliminating pixel compression cycles for metadata-only requests.
  - Added cache management methods `clear_cache(study_uid=None)` with backwards-compatible alias `clear_stress_cache()`.
  - Added automated test case `test_wado_study_cache_and_transcoder_reuse` verifying zero repeated transcoding invocations across instance queries.
- **Zero-Dependency HL7 v2 MLLP Ingestion Subsystem**:
  - Implemented a built-in, non-blocking `asyncio` TCP server listening for HL7 v2 messages using Minimal Lower Layer Protocol (MLLP) on configurable port `GOSMART_MS_HL7_PORT` (default `2575`).
  - Added standard MLLP framing support (`<SB> = 0x0B`, `<EB><CR> = 0x1C 0x0D`) and automatic generation of `ACK^O01` acknowledgement responses (`AA` for application accept, `AE` for error/rejection).
  - Built zero-dependency parser for `ORM^O01` radiology orders extracting patient demographics (`PID-3`, `PID-5`, `PID-7`, `PID-8`), order details (`ORC-1`, `ORC-2`, `ORC-3`, `ORC-7`), procedure and modality attributes (`OBR-4`, `OBR-18`, `OBR-20`, `OBR-24`, `OBR-27`, `OBR-31`, `OBR-32`, `OBR-34`), and custom Study Instance UID (`ZDS-1`).
  - Enforced raw demographic preservation: ingested EHR/RIS demographics are injected directly into active Modality Worklist (MWL) entries without modification (no anonymization, no `GSH-` prefixes, no `_GSH` suffixes).
  - Implemented modality template validation: orders requesting modalities without available template images on disk (e.g. `PET`) are rejected with an MLLP `ACK` containing `MSA|AE|<MsgID>|Rejected: No template images available for modality '<MOD>'`.
  - Implemented active MWL order cancellation: messages with `ORC-1` in `CA`, `OC`, or `DC` locate and immediately purge matching active MWL entries.
  - Added REST management endpoints: `GET /api/v1/hl7/status`, `POST /api/v1/hl7/start`, `POST /api/v1/hl7/stop`, and `POST /api/v1/hl7/simulate`.
- **Zero-Dependency FHIR ServiceRequest & Bundle Ingestion Subsystem**:
  - Implemented RESTful endpoints (`POST /api/v1/fhir_service_request`, `POST /api/v1/fhir/Bundle`, and `POST /api/v1/fhir/ServiceRequest`) to ingest FHIR R4/R5 imaging order bundles.
  - Built zero-dependency FHIR parser using native Pydantic models resolving internal bundle references (`urn:uuid:...` and relative `Patient/123`), mapping `Patient`, `Practitioner`, and `ServiceRequest` attributes directly into active MWL entries.
  - Preserved raw patient demographics and accession identifiers without artificial modification.
  - Supported modality validation returning HTTP 422 with descriptive error messages when requested modalities lack template images.
  - Implemented order revocation: bundles containing ServiceRequests with `status` set to `revoked` or `entered-in-error` immediately purge matching active MWL entries.
- **Developer Testing Utilities (`util/`)**:
  - Added `push_hl7` Command Line Utility (`util/push_hl7.py`, `src/dicom_py_mock_server/utils/push_hl7.py`): Standalone, zero-dependency Python CLI tool to push HL7 messages over MLLP to the mock server (`127.0.0.1:2575`), featuring newline-to-CR normalization, MLLP framing, ACK parsing, and friendly formatted outputs.
  - Added console scripts `push-hl7` and `push_hl7` in `pyproject.toml` (`uv run push-hl7`).
  - Added sample HL7 `ORM^O01` message file `util/orm.txt`.
  - Added `push_fhir.sh` Shell Script (`util/push_fhir.sh`): Executable `curl` script to POST FHIR bundles to `/api/v1/fhir_service_request` with HTTP response validation and formatted JSON rendering via `jq`/`python3`.
  - Added sample FHIR imaging order bundle `util/fhir_order_bundle.json`.
- **Automated Multi-Slice Template, HL7 & FHIR Test Suites**:
  - Added `tests/test_template_datasets.py` with 9 test cases verifying root file rejection, mixed modality rejection, non-image object filtering, series grouping & slice sorting, non-synthetic exact delivery with sequential assignment, synthetic cyclic rotation with stress cloning, transfer syntax conversion logging with direct passthrough verification, non-synthetic Study Description preservation without mockup swapping, and repository template behavior (MR preservation vs CT mockup omission).
  - Added `tests/test_hl7_orm.py` with 8 test cases verifying ORM^O01 parsing, ACK construction, demographic preservation, template validation rejection, order cancellation, downstream DICOM synthesis, and live MLLP socket client communication.
  - Added `tests/test_fhir_service_request.py` with 7 test cases verifying CT/MR MWL creation, modality rejection, order cancellation/revocation, downstream DICOM synthesis, and REST endpoint behavior.
  - Added `tests/test_push_hl7.py` with 9 test cases verifying line normalization, ACK status parsing, default file lookup, live MLLP pushing, error handling, and CLI execution.
- **DICOM Conformance Statement (PS 3.2)**:
  - Added comprehensive, formal DICOM Conformance Statement (`docs/dicom_conformance_statement.md`) adhering to NEMA PS 3.2.
  - Documented supported DIMSE SOP classes (Verification, Patient/Study Root Query/Retrieve C-FIND & C-MOVE, Storage C-STORE SCP/SCU, Modality Worklist C-FIND).
  - Documented supported transfer syntaxes (RAW, JPEG Process 1, JPEG 2000 Lossless/Lossy, RLE Lossless), DICOMweb services (QIDO-RS, WADO-RS, WADO-URI), order ingestion protocols (HL7 v2 MLLP, FHIR ServiceRequest), and deterministic ITU-T X.667 `2.25.` UID generation.


### Fixed
- **DICOM Instance & MWL Date and Time Synchronization**:
  - Fixed an issue where synthesized DICOM instances retained historical template dates and times (e.g., from 2010/2011 template files) for Acquisition Date `(0008,0022)`, Content Date `(0008,0023)`, Series Date `(0008,0021)`, Series Time `(0008,0031)`, Scheduled Procedure Step Date/Time `(0040,0002)/(0040,0003)`, and Performed Procedure Step Date/Time `(0040,0244)/(0040,0245)`.
  - Implemented `DicomGeneratorService.sync_dicom_dates_and_times()` ensuring all date and time attributes across Study, Series, Acquisition, Content, and Procedure Steps (both top-level and sequence items) synchronize to the MWL scheduled study date and time across template synthesis, stress mode, and synthetic generation.
  - Added Scheduled Procedure Step End Date `(0040,0004)` and Scheduled Procedure Step End Time `(0040,0005)` to MWL JSON generation (`MwlGeneratorService.generate_json()`) and dataset conversion (`json_to_dataset()`).
  - Set top-level `StudyDate` and `StudyTime` on MWL datasets matching SPS start date and time.
  - Added unit test cases `test_mwl_generator_sps_and_study_dates`, `test_create_dicom_from_template_date_time_sync`, and `test_create_instances_from_mwl_date_time_sync`.
- **WADO-RS JPEG 2000 & RLE 16-bit Signed Frame Encoding**:
  - Fixed an issue in `DicomWebService.get_encoded_frames()` where CT and other 16-bit signed (`int16`, `PixelRepresentation=1`) datasets had their bit depth incorrectly calculated as 8-bit because `f_arr.dtype == np.uint16` evaluated to `False`. This caused OpenJPEG to encode only the top half of 512x512 images (resulting in a blank rectangular bottom half and truncated dynamic range) and caused RLE encoding to output an invalid single-segment count.
  - Corrected `BitsAllocated`, `BitsStored`, `HighBit`, and `PixelRepresentation` preservation and fallback calculation to fully support signed 16-bit CT/MR data for both `JPEG2000Lossless`/`JPEG2000` and `RLELossless`.
  - Added direct encapsulated frame passthrough: when the active dataset is already encapsulated in the requested transfer syntax, `get_encoded_frames()` extracts encapsulated frames directly via `generate_pixel_data_frame()` without performing redundant decompression and re-encoding.
  - Improved JPEG Baseline 8-bit transcoding for signed 16-bit datasets using dynamic range min-max scaling to `[0, 255]`.
  - Added automated test `test_wado_retrieve_ct_frames_j2k_and_rle_integrity` verifying full 512x512 resolution, `int16` range, and non-blank bottom half for both JPEG 2000 and RLE frames over WADO-RS.

## [0.2.3] - 2026-09-04

### Added
- **Flexible Delimiter Support in DICOMweb `Accept` Headers**:
  - Enhanced `DicomWebService.parse_transfer_syntax_header` to support both standard semicolon-delimited parameters (per DICOM PS3.18 / HTTP RFC 9110, e.g., `multipart/related; type="application/dicom"; transfer-syntax=...`) and comma-delimited parameters (e.g., `multipart/related, type="application/dicom", transfer-syntax=...`).
  - Added support for multi-valued transfer syntax candidate lists separated by either semicolons (`;`) or commas (`,`) within `transfer-syntax="..."` parameter values (e.g., `transfer-syntax="1.2.840.10008.1.2.4.90;1.2.840.10008.1.2.4.50"` or `transfer-syntax="1.2.840.10008.1.2.4.90, 1.2.840.10008.1.2.4.50"`).
  - Added support for semicolon- and comma-separated transfer syntax lists in direct request headers (`transfer-syntax`, `X-Transfer-Syntax`), query parameters (`?transferSyntax=UID1;UID2` / `?transferSyntax=UID1,UID2`), and direct `Accept` header values (e.g., `JPEG2000; RAW` or `JPEG2000, RAW`).
  - Added internal helper `_extract_candidates_from_list` for consistent tokenization and stripping of delimiter-separated syntax candidates.
  - Added automated test suite `test_wado_accept_header_semicolon_and_comma_separation` in `tests/test_dicomweb.py` covering standard semicolon, comma, and mixed delimiter headers, candidate lists, wildcard fallbacks, and end-to-end WADO-RS retrieval transcoding.

### Changed
- **De-Identification Documentation**:
  - Updated `README.md` to reference the [GoSmart.Health DICOM RS Transformer](https://github.com/gosmart-health/dicom-rs-transformer) for full standard-compliant DICOM de-identification workflows alongside the mock server.

## [0.2.2] - 2026-09-02

### Added
- **High-Throughput Stress Mode (`GOSMART_MS_STRESS`)**:
  - Implemented server-wide stress mode controlled via `GOSMART_MS_STRESS=true/false` (or alias `STRESS`, defaults to `false`).
  - **Single Frame Compression Precomputation**: In stress mode, image matrix rendering and compression (OpenJPEG JPEG 2000, Pillow JPEG Baseline, pylibjpeg RLE) are executed only once per study or series. Subsequent instances clone the precomputed compressed frame payload, avoiding repetitive CPU-heavy encoding and yielding >3x to >10x generation speedup.
  - **Selective Demographics Overlay**: Burns patient and study demographics (`Patient Name`, `Patient ID`, `Study Date Study Time`) into the base matrix image, while omitting the per-slice overlay line (`Image: <number>`) to preserve identical pixel data across instances.
  - **DIMSE Association Transfer Syntax Negotiation**: Storage presentation context transfer syntax negotiated at association start is passed directly to the generator, computing the single compressed frame natively in the negotiated syntax for C-MOVE and C-STORE push workflows.
  - **WADO-RS First-Request Transfer Syntax Caching**: In WADO-RS, the transfer syntax from the first image request sets the cached transfer syntax and compressed frame for the study, which is reused for subsequent study, series, or instance requests.
  - **Standards Compliance & Deterministic UIDs**: Each synthesized instance retains a unique `SOPInstanceUID`, `MediaStorageSOPInstanceUID`, and sequential `InstanceNumber`, maintaining strict DICOM Part 10 conformance.
  - **Request-Level Overrides**: Added `stress: bool | None` and `include_slice_overlay: bool | None` options to `MockDicomRequest` and `RawImageGeneratorRequest` for granular per-request control.
  - **Cache Management**: Added `clear_stress_cache()` to `DicomWebService` for clearing cached study transfer syntaxes and datasets between test cycles.
  - **Automated Stress Test Suite**: Added `tests/test_stress_mode.py` with 8 dedicated test cases validating environment variable parsing, demographics text vs omitted slice overlays, single-frame byte identity, WADO stickiness, and performance speedup.

## [0.2.1] - 2026-09-02

### Added
- **Dynamic WADO-RS Transfer Syntax Negotiation**:
  - Implemented dynamic, per-request transfer syntax negotiation for all 6 supported DICOM transfer syntaxes:
    - JPEG Baseline Process 1 (`1.2.840.10008.1.2.4.50`)
    - JPEG 2000 Lossless (`1.2.840.10008.1.2.4.90`)
    - JPEG 2000 Lossy (`1.2.840.10008.1.2.4.91`)
    - RLE Lossless (`1.2.840.10008.1.2.5`)
    - Explicit VR Little Endian (`1.2.840.10008.1.2.1`)
    - Implicit VR Little Endian (`1.2.840.10008.1.2`)
  - Enhanced `parse_transfer_syntax_header` to parse standard `transfer-syntax` parameters, media types (`type="image/jpeg"`, `type="image/jp2"`, `type="image/jpx"`, `type="image/rle"`, `type="application/octet-stream"`), direct headers (`transfer-syntax`, `X-Transfer-Syntax`), and query parameters (`?transferSyntax=...`).
  - Added multi-syntax frame transcoding (`get_encoded_frames`) in `DicomWebService`, encoding frame pixel arrays into JPEG (`image/jpeg`), JPEG 2000 (`image/jp2`), RLE (`image/rle`), or raw uncompressed octet-streams (`application/octet-stream`).
  - Updated WADO-RS `/frames/{frameList}` endpoint to return multipart frame payloads with appropriate `Content-Type` matching the negotiated transfer syntax.
  - Added transfer syntax parameter support to WADO-RS metadata endpoints (`/metadata`) to optionally reflect negotiated pixel attributes (such as 8-bit dynamic range for JPEG Baseline) in metadata JSON responses.
- **WADO Study Download Utility Scripts**:
  - Added `wado_download_study.py` standalone utility script to download complete DICOM studies via WADO-RS and extract individual `.dcm` instances into a destination directory without external dependencies.
  - Added `wado_download_study.sh` helper shell script for automated testing.
- **High-Volume Stress Testing Support (Up to 1024 Slices)**:
  - Expanded `MockDicomRequest.num_instances` upper validation bound from 100 to 1024 instances (`le=1024`) for high-volume stress testing.
  - Updated MCP tool schema definition for `num_instances` to accept up to 1024 slices.
  - Updated WADO-RS study, series, and metadata endpoints (`/studies/{studyUID}`, `/series/{seriesUID}`, `/metadata`) to support query parameters (`limit`, `slices`, `count`, `numInstances`, `num_instances`).
  - Ensured WADO-RS retrieval follows the actual number of slices generated for the requested study/series rather than truncating at an arbitrary fixed 100 limit.
- **Enhanced Logging**:
  - Automatically log caller `method_name` and `func_name` across structured JSON log events.
  - Log incoming HTTP and DICOMweb request headers (`Accept`) and resolved transfer syntaxes.

### Fixed
- **Pixel Data Corruption in Metadata Extraction**:
  - Fixed shallow copy bug in `DicomWebService.get_metadata` where `ds.copy()` mutated the in-memory dataset, inadvertently stripping `PixelData` and causing subsequent frame retrievals to fail. Switched to `copy.deepcopy` to maintain dataset integrity.
- **WADO-RS Transfer Syntax Enforcement**:
  - Resolved issue where clients requesting JPEG Process 1 received 12-bit uncompressed frames due to server-wide environment variable defaults. WADO-RS now strictly honors client-requested transfer syntaxes.
- **SCU Presentation Context Negotiation**:
  - Cleaned up SCU presentation context syntax negotiation to propose the specific configured target syntax.

## [0.2.0] - 2026-09-01

### Added
- **DICOMweb Standard Protocol Services (PS 3.18)**:
  - **QIDO-RS (Query based on ID for DICOM Objects)**:
    - Implemented RESTful query endpoints: `/dicomweb/studies`, `/dicomweb/studies/{studyUID}/series`, `/dicomweb/studies/{studyUID}/series/{seriesUID}/instances`, and `/dicomweb/instances`.
    - Supports query matching filters (`PatientID`, `PatientName`, `StudyDate`, `ModalitiesInStudy`, `Modality`, `AccessionNumber`, `fuzzyMatching`), field projection (`includefield`), and pagination (`limit`, `offset`).
    - Returns standard DICOM JSON format (`application/dicom+json`).
  - **WADO-RS (Web Access to DICOM Objects by RESTful Services)**:
    - Implemented retrieve endpoints for studies, series, instances, and frame objects (`/dicomweb/studies/{studyUID}`, `/dicomweb/studies/{studyUID}/series/{seriesUID}`, `/dicomweb/studies/{studyUID}/series/{seriesUID}/instances/{sopUID}`).
    - Full metadata retrieval (`/metadata`) returning bulk JSON dataset hierarchy.
    - Rendered consumer format retrieval (`/rendered`) providing server-side dynamic rendering to JPEG and PNG with frame indexing (`frame=N`), quality control (`quality=1-100`), and window level adjustments.
    - Multipart DICOM Part 10 packaging (`multipart/related; type="application/dicom"`).
  - **STOW-RS (Store Over the Web by RESTful Services)**:
    - Implemented web-based DICOM ingestion endpoints (`POST /dicomweb/studies` and `POST /dicomweb/studies/{studyUID}`).
    - Parses `multipart/related` payloads containing DICOM Part 10 streams, stores instances to local storage directory, and returns standard XML/JSON STOW response headers.
  - **WADO-URI (Web Access to DICOM Persistent Objects via URI)**:
    - Implemented legacy single-part HTTP GET interface (`/dicomweb/wado`) supporting `requestType=WADO`, `contentType=application/dicom`, `contentType=image/jpeg`, `contentType=image/png`, frame extraction, and transfer syntax negotiation.
- **Design & Specification Documentation**:
  - Updated Software Requirements Specification (`gsms_000_software_requirements_spec.md`), System Design (`gsms_010_system_design_specification.md`), Verification Plan (`gsms_030_verification_and_validation_plan.md`), Traceability Matrix (`gsms_040_traceability_matrix.md`), and `README.md` with complete DICOMweb endpoints and testing instructions.

### Fixed
- **Pydicom 4.0 Compatibility & Deprecation Cleanup (`generator.py`)**:
  - Removed deprecated kwargs `is_implicit_VR=False` and `is_little_endian=True` in `FileDataset(...)` initialization in `DicomGeneratorService.create_dicom_file`.
  - Removed deprecated property mutations `ds.is_implicit_VR` and `ds.is_little_endian` in `apply_transfer_syntax`.
  - Cleared dataset internal read-encoding flags (`_is_implicit_VR`, `_is_little_endian`, `_read_implicit`, `_read_little` set to `None`) so in-memory synthesized DICOM instances correctly adhere to their `file_meta.TransferSyntaxUID` without defaulting to Implicit VR Little Endian during `pynetdicom` C-STORE operations.
- **Test Suite Modernization (`test_generator.py`)**:
  - Updated transfer syntax assertion checks to use standard `file_meta.TransferSyntaxUID.is_implicit_VR` and `file_meta.TransferSyntaxUID.is_little_endian` properties.

## [0.1.1] - 2026-09-01

### Added
- **Direct MicroDICOM Viewer Integration Tests**:
  - Added `test_microdicom_send_jpeg2000_lossless_from_ct_small_template` verifying template-based JPEG 2000 Lossless DICOM synthesis, presentation context negotiation, and C-STORE push directly to MicroDICOM Viewer (`127.0.0.1:11113`, `AE_Title=MDICOM`).
  - Added TCP port availability helper (`_is_microdicom_available()`) to gracefully skip port 11113 integration tests via `pytest.skip()` during offline CI or development environments.

### Fixed
- **DICOM Transfer Syntax Association Negotiation (`scp.py`)**:
  - Fixed Storage SCU requested presentation contexts in C-MOVE sub-operations and C-STORE pushes to propose the specific configured `target_syntax` (`JPEG2000_LOSSLESS`, `RAW`, `RLE`, `JPEG`).
  - Resolved association negotiation failure where DICOM viewers (such as MicroDICOM) selected alternate uncompressed or JPEG Baseline transfer syntaxes when multiple syntaxes were offered in a single context, causing subsequent compressed C-STORE sub-operations to fail.
  - Maintained full multi-syntax support (`SUPPORTED_TRANSFER_SYNTAXES`) for incoming Storage SCP operations.
- **Template DICOM Synthesis & Dimension Scaling (`generator.py`)**:
  - Fixed synthesized DICOM instance dimensions to consistently default to `512`x`512` (with dynamic range patterns and burned-in metadata) rather than inheriting smaller dimensions from base template files (e.g. `templates/CT_small.dcm` 128x128).
  - Cleaned up duplicate keyword arguments in `DicomGeneratorService.create_instances_from_mwl`.
- **Default Transfer Syntax**:
  - Updated default `transfer_syntax` from `"RAW"` to `"JPEG2000_LOSSLESS"` in application config and generation fallbacks.

## [0.1.0] - 2026-08-31

### Added
- **Deterministic ITU-T X.667 / ISO/IEC 9834-8 DICOM UID Generation (Issue #8)**:
  - Implemented standards-compliant `2.25.<u128>` DICOM UID construction adhering to DICOM PS 3.5 Annex B.2 using SHA-1 (UUIDv5, default) and MD5 (UUIDv3) over a persistent namespace UUID (`GOSMART_MS_NAMESPACE_UUID`, default `6ba7b810-9dad-11d1-80b4-00c04fd430c8`).
  - Hierarchical deterministic derivation: StudyInstanceUID from `PatientName`, `PatientID`, and `AccessionNumber`; SeriesInstanceUID from `StudyUID` and `SeriesNumber`; SOPInstanceUID from `SeriesUID` and `InstanceNumber`.
  - Privacy and PHI protection preventing raw identifier strings from leaking into DICOM UIDs while guaranteeing reproducible generation across test iterations.
  - Configuration support via `GOSMART_MS_NAMESPACE_UUID` and `GOSMART_MS_UID_VERSION`.
- **C-STORE Association CSV Audit Logging (Issue #3)**:
  - Automated generation of CSV audit logs upon completion of C-STORE transfers (SCU move/push, C-MOVE retrievals, and incoming Storage SCP transactions).
  - Generates UTC-timestamped audit files `<yyyymmddhhmmss>_<AE_Title>.csv` in configurable path `GORMART_MS_CSV_PATH` (default `./csv`).
  - Logs header columns: `Date,Time,Destination AE,Status,Patient Name,Patient ID,Accession Number,Study UID,Series UID,Instance UID,Transfer Rate kb/s` with statuses `Accepted`, `Rejected`, `No Connection`, `Dropped`.
- **Physician & Institution Demographics & Propagation (Issue #5)**:
  - Initializes synthetic pools of Referring Physician, Performing Physician, and Reading Physician names on startup with configurable `GOSMART_MS_PN_SUFFIX` (default `_GSH`) and default `GORMART_MS_INSTITUTION_NAME` (`GO SMART CLINIC`).
  - Propagates Referring Physician (`0008,0090`), Performing Physician (`0008,1050`), Reading Physician (`0008,1060`), and Institution Name (`0008,0080`) attributes across MWL entries, SOP instances, and C-MOVE network transfers.

## [0.0.2] - 2026-08-30
- **Fixed Issue 5**: Fixed the bug where C-FIND does not return all needed attributes.

## [0.0.1] - 2026-08-28

### Added
- **Synthetic DICOM P10 Generator**: Generates realistic, fully customizable DICOM Part 10 files with configurable Patient, Study, Series, and SOP Instance attributes.
- **Pixel Data Synthesis Engine**: Generates 12-bit dynamic range test patterns [0, 4095] with 4 monotonic gradient segments and burned-in OCR metadata headers.
- **DICOM Network Services (SCP)**: Embedded `pynetdicom` Application Entity listener supporting C-ECHO (Verification), C-FIND (Query), C-MOVE/C-GET (Retrieve), and C-STORE (Storage).
- **Modality Worklist (MWL) Service**: Automated background MWL schedule generation modeling realistic business hours (9 AM–5 PM) vs off-peak rates.
- **REST API Suite**: FastAPI endpoints for on-demand DICOM synthesis (`/api/v1/generate`, `/api/v1/generate/raw`), MWL querying and management (`/api/v1/mwl`), and DICOM SCP lifecycle controls (`/api/v1/scp`).
- **Model Context Protocol (MCP) SSE Transport**: Full MCP Server-Sent Events interface exposing tools for AI assistants (AntiGravity, Claude Desktop, Cursor) to automate DICOM testing workflows.
- **Transfer Syntax Support**: Support for `RAW` (Explicit VR Little Endian), `JPEG` (Process 1 Baseline), `JPEG2000` (Lossless), and `RLE` encodings.
- **Startup Licensing & Non-Clinical Notice**: Structured notice logging on application startup: `Created by Gosmart.Health (info@gosmart.health) 2026, Apache 2.0 License, Not for clinical use.`
- **Configuration & Logging**: Environment variable configuration via `pydantic-settings` and structured JSON-lines logging with timed file rotation.
- **Continuous Integration (CI)**: GitHub Actions workflow on Pull Requests to `main` featuring `uv lock` verification, `ruff` linting and formatting gates, `pip-audit` package vulnerability scanning, and pytest test matrix across x86 Linux (`ubuntu-latest`) and x86 Windows (`windows-latest`) for Python 3.10–3.14.
- **Software Bill of Materials (SBOM)**: CycloneDX 1.6 compliant `sbom.json` generation and automated validation via `cyclonedx-bom`.
- **Comprehensive Test Suite**: Unit and integration test coverage verifying Pydantic models, DICOM generator, SCP network handlers, and MCP SSE sessions.

### Security
- **Synthetic PHI Safeguard**: All generated patient names, IDs, and accessions are strictly synthetic, preventing unintentional ingestion of real clinical PHI.
- **Default Loopback Binding**: REST and MCP HTTP services bind to local loopback (`127.0.0.1`) by default to prevent unintended exposure to external networks.
- **SOUP & Dependency Auditing**: Continuous dependency vulnerability monitoring with `pip-audit` and deterministic builds locked with `uv.lock`.
