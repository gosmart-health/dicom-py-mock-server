# Requirements Traceability Matrix (RTM)

**Document ID:** RTM-DPMS-001  
**Project:** `dicom-py-mock-server`  
**Regulatory Standard Alignment:** IEC 62304 Clause 5.1.1 / 5.2.6, FDA Design Controls  

---

## 1. Bi-Directional Traceability Overview

This matrix establishes complete bi-directional traceability linking **Software Requirements (SRS)** $\leftrightarrow$ **System Design Specs (SDS)** $\leftrightarrow$ **Software Hazards (ISO 14971)** $\leftrightarrow$ **Verification Test Suites (V&V)**.

---

## 2. Traceability Matrix

| Requirement ID | Software Requirement Description | Design Spec Module | Hazard ID | Risk Mitigation | Verification Test Method | Pass Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **REQ-FUN-001** | REST API Generation Endpoint | `src/dicom_py_mock_server/api/routes.py` | HAZ-004 | Pydantic payload validation | Integration test `test_api.py::test_generate_endpoint` | Pass |
| **REQ-FUN-002** | Pydantic Schema Validation | `src/dicom_py_mock_server/models/dicom.py` | HAZ-004 / HAZ-005 | Schema bounds & type validation | Integration test `test_api.py::test_generate_endpoint` | Pass |
| **REQ-FUN-003** | Synthetic DICOM Dataset Creation | `src/dicom_py_mock_server/services/generator.py` | HAZ-001 / HAZ-002 | FileMetaDataset & pydicom formatting | Unit test `test_generator.py::test_dicom_file_generation` | Pass |
| **REQ-FUN-004** | DICOM Verification SCP (C-ECHO) | `src/dicom_py_mock_server/services/scp.py` | HAZ-003 | pynetdicom Verification context handler | Unit test `test_api.py::test_scp_status_endpoint` | Pass |
| **REQ-FUN-005** | DICOM Query SCP (C-FIND) | `src/dicom_py_mock_server/services/scp.py` | HAZ-003 | Patient/Study Root C-FIND context handlers | Unit test `test_api.py::test_scp_status_endpoint` | Pass |
| **REQ-FUN-006** | DICOM Storage SCP (C-STORE) | `src/dicom_py_mock_server/services/scp.py` | HAZ-003 | StoragePresentationContexts registration | Unit test `test_api.py::test_scp_status_endpoint` | Pass |
| **REQ-FUN-007** | Modality Worklist SCP (MWL) | `src/dicom_py_mock_server/services/scp.py` | HAZ-003 | ModalityWorklistInformationFind registration | Unit test `test_api.py::test_scp_status_endpoint` | Pass |
| **REQ-FUN-008** | DICOM SCP Lifecycle Control | `src/dicom_py_mock_server/api/routes.py` | HAZ-003 | Non-blocking thread lifecycle control | Integration test `test_api.py::test_scp_status_endpoint` | Pass |
| **REQ-FUN-009** | Health Check Endpoint | `src/dicom_py_mock_server/api/routes.py` | - | Standard health status payload | Integration test `test_api.py::test_health_endpoint` | Pass |
| **REQ-FUN-010** | Configurable Storage Directory | `src/dicom_py_mock_server/config.py` | HAZ-005 | Target directory override setting | Unit test `test_api.py::test_generate_endpoint` | Pass |
| **REQ-FUN-011** | Template SOP Modality Worklist | `src/dicom_py_mock_server/services/generator.py` | HAZ-006 | Template SOP parsing & gender name JSON synthesizer | Unit test `test_generator.py::test_template_sop_mwl` | Pass |
| **REQ-FUN-012** | Template SOP Instance Synthesis | `src/dicom_py_mock_server/services/generator.py` | HAZ-006 | SOP baseline cloning & tag re-serialization | Unit test `test_generator.py::test_template_sop_synthesis` | Pass |
| **REQ-FUN-013** | OCR Burned-In Text Image Generation | `src/dicom_py_mock_server/services/generator.py` | HAZ-007 | High-contrast OCR text rendering engine | Unit test `test_generator.py::test_ocr_burned_in_text` | Pass |
| **REQ-FUN-014** | REST APIs for Worklist & Image Control | `src/dicom_py_mock_server/api/routes.py` | HAZ-004 | Pydantic payload validation endpoints | Integration test `test_api.py::test_worklist_generate_endpoint` | Pass |
| **REQ-FUN-015** | Query/Retrieve & MWL Scenario Support | `src/dicom_py_mock_server/services/scp.py` | HAZ-003 | C-FIND, C-MOVE, C-GET, MWL SCP handlers | Integration test `test_api.py::test_query_retrieve_scenarios` | Pass |
| **REQ-FUN-016** | Scheduled Auto-Push Delivery | `src/dicom_py_mock_server/services/scheduler.py` | HAZ-008 | 9-5 peak & off-peak background scheduler | Integration test `test_scheduler.py::test_autopush_scheduling` | Pass |
| **REQ-FUN-017** | Headless CI/CD Test Automation | `src/dicom_py_mock_server/services/scp.py` | HAZ-003 | Non-blocking headless execution thread | System test `test_headless_scp.py::test_ci_cd_headless_execution` | Pass |
| **REQ-FUN-018** | Headless Stress Testing | `src/dicom_py_mock_server/services/generator.py` | HAZ-009 | High-concurrency ephemeral synthesis | System test `test_stress.py::test_high_concurrency_stress` | Pass |
| **REQ-FUN-019** | Physician & Institution Demographics Generation | `src/dicom_py_mock_server/services/mwl_generator.py` & `person_generator.py` | HAZ-006 | Startup pool generation & random assignment | Unit test `test_physicians_and_institution.py::test_mwl_generator_initial_physician_pools` | Pass |
| **REQ-FUN-020** | Physician & Institution SOP Instance Propagation | `src/dicom_py_mock_server/services/generator.py` | HAZ-001 | SOP instance dataset attribute propagation | Unit test `test_physicians_and_institution.py::test_sop_instance_generation_attribute_propagation_from_mwl` | Pass |
| **REQ-FUN-021** | C-STORE Association CSV Audit Logging | `src/dicom_py_mock_server/services/csv_audit.py` & `scp.py` | HAZ-003 / HAZ-005 | Association session tracking & local disk CSV serialization | Integration tests `test_cstore_audit.py::test_push_is_audited_per_instance`, `test_cstore_audit.py::test_incoming_association_is_audited_once`, `test_cstore_audit.py::test_move_and_get_are_audited` | Pass |
| **REQ-FUN-022** | Deterministic ITU-T X.667 2.25 DICOM UID Generation | `src/dicom_py_mock_server/services/uid_generator.py` | HAZ-001 / HAZ-006 | Cryptographic namespace UUIDv5/v3 hashing & hierarchy chaining | Unit test `test_uid_generator.py::test_study_uid_determinism_and_components` | Pass |
| **REQ-FUN-023** | Transfer Syntax Encoding & Raw-First Pipeline | `src/dicom_py_mock_server/services/generator.py` & `scp.py` | HAZ-001 / HAZ-003 | Raw matrix synthesis, in-place compress, UID retention, context advertisement | Unit test `test_generator.py::test_transfer_syntax_swapping_raw_jpeg_jpeg2000` | Pass |
| **REQ-FUN-024** | DICOMweb QIDO-RS Query Services | `src/dicom_py_mock_server/services/dicomweb.py` & `api/dicomweb_routes.py` | HAZ-004 | Standard DICOM JSON serialization & query filtering | Integration test `test_dicomweb.py::test_qido_search_studies_all` | Pass |
| **REQ-FUN-025** | DICOMweb WADO-RS Retrieve & Transfer Syntax Negotiation | `src/dicom_py_mock_server/services/dicomweb.py` & `api/dicomweb_routes.py` | HAZ-001 / HAZ-003 | Multipart serialization & on-the-fly syntax transcoding | Integration test `test_dicomweb.py::test_wado_retrieve_transfer_syntax_negotiation` | Pass |
| **REQ-FUN-026** | DICOMweb WADO-RS Rendered Views & WADO-URI | `src/dicom_py_mock_server/services/dicomweb.py` & `api/dicomweb_routes.py` | HAZ-004 | Normalized 8-bit image rendering & legacy WADO-URI route | Integration test `test_dicomweb.py::test_wado_rendered_jpeg_and_png` | Pass |
| **REQ-FUN-027** | High-Throughput Stress Mode (`GOSMART_MS_STRESS`) | `src/dicom_py_mock_server/services/generator.py`, `dicomweb.py`, `scp.py` | HAZ-001 / HAZ-009 | Single frame compression, demographics overlay only, syntax reuse | Integration test `test_stress_mode.py::test_create_instances_from_mwl_stress_mode_reuses_compressed_frame` | Pass |
| **REQ-FUN-028** | Multi-Slice Template Subfolder Loading & Modality Purity | `src/dicom_py_mock_server/services/mwl_generator.py` & `models/template.py` | HAZ-006 | Subfolder validation, modality tag discovery, purity check, non-image exclusion | Unit test `test_template_datasets.py::test_mixed_modality_folder_raises_error` | Pass |
| **REQ-FUN-029** | Non-Synthetic Exact Delivery & Synthetic Slice Modes | `src/dicom_py_mock_server/services/generator.py` & `mwl_generator.py` | HAZ-001 / HAZ-009 | Exact slice delivery, round-robin template picking, template study description preservation, pixel preservation, cyclic rotation | Unit test `test_template_datasets.py::test_create_instances_from_mwl_non_synthetic_exact_delivery` & `test_non_synthetic_preserves_template_study_description_and_does_not_swap_with_mockups` | Pass |
| **REQ-PERF-004** | Ephemeral On-The-Fly Generation | `src/dicom_py_mock_server/services/generator.py` | HAZ-009 | In-memory byte streaming & low disk usage | System test `test_stress.py::test_ephemeral_disk_footprint` | Pass |
| **REQ-REG-001** | DICOM Part 10 Format | `src/dicom_py_mock_server/services/generator.py` | HAZ-001 / HAZ-002 | `enforce_file_format=True` setting | Unit test `test_generator.py::test_dicom_file_generation` | Pass |
| **REQ-REG-004** | Local Network Intended Use | `src/dicom_py_mock_server/main.py` | HAZ-010 | Non-clinical warning banner & OpenAPI disclaimers | Unit test `test_main.py::test_non_clinical_disclaimer` | Pass |
| **REQ-REG-005** | ITU-T X.667 / ISO/IEC 9834-8 & DICOM PS 3.5 Annex B.2 | `src/dicom_py_mock_server/services/uid_generator.py` | HAZ-001 | Version/variant bitfields, 2.25 prefix, length <= 64 validation | Unit test `test_uid_generator.py::test_uuid_bitfields_itu_t_x667_compliance` | Pass |
| **REQ-FUN-035** | MCP Dynamic Server Configuration Management | `src/dicom_py_mock_server/services/mcp.py` | - | Dynamic AppConfig inspection & update across services | Integration test `test_mcp_sse.py::test_mcp_tools_and_prompts` | Pass |
| **REQ-FUN-036** | MCP Clinical Scanning Order Generation | `src/dicom_py_mock_server/services/mcp.py` & `mwl_generator.py` | HAZ-006 | Scanning order MWL entry generation with required clinical fields | Integration test `test_mcp_sse.py::test_mcp_tools_and_prompts` | Pass |
| **REQ-FUN-037** | MCP Active Worklist Inspection & Order Purge | `src/dicom_py_mock_server/services/mcp.py` & `mwl_generator.py` | HAZ-003 | Worklist inspection & order cancellation by accession number | Integration test `test_mcp_sse.py::test_mcp_tools_and_prompts` | Pass |
| **REQ-FUN-038** | Automated Study Push (Auto-Push) Configuration & REST API | `src/dicom_py_mock_server/services/scp.py` & `api/routes.py` | HAZ-003 / HAZ-008 | Background thread worker, stop Event, and target AE schema validation | Integration test `test_api.py::test_auto_push_endpoints` & `test_auto_push.py::test_auto_push_workflow` | Pass |
| **REQ-FUN-039** | MCP Automated Study Push Tool | `src/dicom_py_mock_server/services/mcp.py` & `scp.py` | HAZ-003 | MCP tool target AE schema validation & thread dispatch | Integration test `test_auto_push.py::test_mcp_auto_push_tool` | Pass |
| **REQ-FUN-040** | Synthea FHIR R4 Bundle Ingestion & Coherent MWL/Study/Series/DICOM Generation | `src/dicom_py_mock_server/services/synthea_utils.py`, `mwl_generator.py`, `api/fhir_routes.py` | HAZ-004 / HAZ-006 | Two-pass prerequisite bundle validation, additive caching, coherent MWL & DICOM generation | Integration tests `test_synthea_api.py::test_synthea_load_workflow`, `test_synthea_utils.py` | Pass |
| **REQ-FUN-041** | Synthea Memory-Resident Resource Query Endpoints | `src/dicom_py_mock_server/services/synthea_utils.py` & `api/fhir_routes.py` | HAZ-004 | In-memory cache query endpoints with deduplication & query parameters | Integration tests `test_synthea_api.py::test_synthea_resource_queries` | Pass |
