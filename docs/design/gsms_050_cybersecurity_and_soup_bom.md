# Cybersecurity Profile & Software Bill of Materials (SBOM)

**Document ID:** SEC-DPMS-001  
**Project:** `dicom-py-mock-server`  
**Regulatory Standard Alignment:** FDA Cybersecurity in Medical Devices Guidance (2023), IEC 62304 SOUP Evaluation  

---

## 1. Executive Summary & Security Model

This document details the Software Bill of Materials (SBOM), SOUP (Software of Unknown Provenance) risk management, cybersecurity controls, and synthetic data safety safeguards for `dicom-py-mock-server`.

---

## 2. Software Bill of Materials (SBOM) / SOUP Inventory

| Component Name | Version / Spec | License | Source / Repository | Purpose | SOUP Risk Assessment |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`fastapi`** | `>=0.110.0` | MIT | PyPI / `fastapi` | Web framework & OpenAPI routing | Low risk; widely adopted standard framework. |
| **`pydantic`** | `>=2.6.0` | MIT | PyPI / `pydantic` | Data validation & schema serialization | Low risk; standard core Python validation library. |
| **`pydicom`** | `>=2.4.0` | MIT | PyPI / `pydicom` | DICOM file read/write & dataset generation | Low risk; primary open-source DICOM library. |
| **`pynetdicom`** | `>=2.0.0` | MIT | PyPI / `pynetdicom` | DICOM network protocol engine (SCP/SCU) | Low risk; standard Python DICOM networking engine. |
| **`uvicorn`** | `>=0.28.0` | BSD-3-Clause | PyPI / `uvicorn` | ASGI web server implementation | Low risk; high-performance ASGI server. |
| **`pillow`** | `>=10.0.0` | HPND | PyPI / `pillow` | Image rendering & burned-in OCR text generation | Low risk; standard Python imaging library. |
| **`pytest`** | `>=8.0.0` | MIT | PyPI / `pytest` | Test execution & verification runner | Low risk; development test runner only. |

---

## 3. Cybersecurity & Data Integrity Safeguards

### 3.1 Network Endpoint Security
* **No authentication:** no interface authenticates its callers. Anyone who can reach a port can use it, so run the server only on a trusted network.

| Interface | Default address | Setting |
| :--- | :--- | :--- |
| REST, DICOMweb, and MCP (HTTP) | `127.0.0.1` (this machine only) | `GOSMART_MS_HOST` |
| DICOM SCP, port `11114` | `0.0.0.0` (all interfaces) | `GOSMART_MS_SCP_HOST` |
| HL7 v2 MLLP, port `2575` | `0.0.0.0` (all interfaces) | `GOSMART_MS_HL7_HOST` |

* The DICOM and HL7 listeners accept other machines by default, because their purpose is to be called by modalities and information systems under test. The Docker image also serves HTTP on all interfaces.
* **CORS:** any browser origin may call the HTTP API by default, without credentials, so that web viewers work. Set `GOSMART_MS_CORS_ORIGINS` to restrict it. CORS does not restrict clients other than browsers.

### 3.2 Operational Security & Deployment Boundary
* **Local Network Limitation:** `dicom-py-mock-server` is designed exclusively for deployment on local networks as a Mock SCP for headless test automation in CI/CD pipelines and stress testing.
* **Non-Clinical Boundary:** It is strictly **not intended for clinical production use or clinical uptime evaluation**. Downstream medical device manufacturers needing clinical-grade implementations must consult [GoSmart.health](https://gosmart.health).

### 3.3 Data Handling and Privacy
* **The server stores whatever is sent to it.** Images received by C-STORE or STOW-RS are saved to disk unchanged, and orders received by HL7 or FHIR are held in the worklist. Nothing is de-identified, and nothing deletes the saved files automatically.
* **Logs and audit files** can contain patient names and IDs, including the C-STORE audit CSV files.
* **Generated data** is synthetic when it comes from the built-in generator. Data taken from templates, a FHIR server, or received messages is as identifiable as its source.
* **QA tool, not a production server:** users must not make this service available on a public network. Use synthetic or de-identified test data.

### 3.4 Dependency Management & Vulnerability Tracking
* All dependencies are locked using `uv.lock` to ensure deterministic builds.
* Software updates and SOUP vulnerability monitoring are conducted continuously via automated tools (`uv`, `pip-audit`, GitHub Security Advisories, and GitHub Actions CI).
* A standard machine-readable CycloneDX 1.6 Software Bill of Materials is maintained at [`sbom.json`](../../sbom.json) and validated in CI using `cyclonedx-bom`.


