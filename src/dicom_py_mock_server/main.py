"""Main FastAPI application entry point for dicom-py-mock-server."""

import asyncio
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from dicom_py_mock_server.api import dicomweb_router, fhir_router, hl7_router, hl7_server, mcp_router, router
from dicom_py_mock_server.api.routes import mwl_service, scp_service
from dicom_py_mock_server.config import config
from dicom_py_mock_server.logging_config import get_logger, setup_logging
from dicom_py_mock_server.services.dicomweb import DicomWebError

# Initialize logging system
setup_logging(config)
logger = get_logger(__name__)

STARTUP_NOTICE = """
 ██████╗  ██████╗ ███████╗███╗   ███╗ █████╗ ██████╗ ████████╗
██╔════╝ ██╔═══██╗██╔════╝████╗ ████║██╔══██╗██╔══██╗╚══██╔══╝
██║  ███╗██║   ██║███████╗██╔████╔██║███████║██████╔╝   ██║
██║   ██║██║   ██║╚════██║██║╚██╔╝██║██╔══██║██╔══██╗   ██║
╚██████╔╝╚██████╔╝███████║██║ ╚═╝ ██║██║  ██║██║  ██║   ██║
 ╚═════╝  ╚═════╝ ╚══════╝╚═╝     ╚═╝╚═╝  ╚═╝╚═╝  ╚═╝   ╚═╝

███╗   ███╗ ██████╗  ██████╗██╗  ██╗
████╗ ████║██╔═══██╗██╔════╝██║ ██╔╝
██╔████╔██║██║   ██║██║     █████╔╝
██║╚██╔╝██║██║   ██║██║     ██╔═██╗
██║ ╚═╝ ██║╚██████╔╝╚██████╗██║  ██╗
╚═╝     ╚═╝ ╚═════╝  ╚═════╝╚═╝  ╚═╝

███████╗███████╗██████╗ ██╗   ██╗███████╗██████╗
██╔════╝██╔════╝██╔══██╗██║   ██║██╔════╝██╔══██╗
███████╗█████╗  ██████╔╝██║   ██║█████╗  ██████╔╝
╚════██║██╔══╝  ██╔══██╗╚██╗ ██╔╝██╔══╝  ██╔══██╗
███████║███████╗██║  ██║ ╚████╔╝ ███████╗██║  ██║
╚══════╝╚══════╝╚═╝  ╚═╝  ╚═══╝  ╚══════╝╚═╝  ╚═╝

Created by Gosmart.Health (info@gosmart.healt) 2026, Apache 2.0 License, Not for clinical use.
"""


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan event context manager for FastAPI application."""
    logger.info(STARTUP_NOTICE)
    logger.info("app_starting", app_name=config.app_name, version=config.app_version)

    loop = asyncio.get_running_loop()
    scp_service.set_event_loop(loop)
    mwl_service.set_event_loop(loop)
    mwl_service.set_scp_service(scp_service)

    # 1. Seed initial active mock studies across the retention window
    if str(config.generator_mode).strip().lower() == "fhir":
        seeded = await mwl_service.seed_initial_fhir_entries(count=1)
        logger.info("initial_fhir_studies_seeded", count=len(seeded))
    else:
        seeded = mwl_service.seed_initial_entries(count=10)
        logger.info("initial_mock_studies_seeded", count=len(seeded))

    # 2. Start background MWL automated generation loop
    mwl_service.start_auto_generation()

    # 3. Start DICOM SCP listener (C-ECHO, C-FIND, C-MOVE, C-STORE, MWL)
    try:
        if not scp_service.is_running:
            scp_service.start()
        logger.info(
            "dicom_scp_started_on_startup",
            ae_title=scp_service.ae_title,
            port=scp_service.port,
            is_running=scp_service.is_running,
        )
    except Exception as exc:
        logger.error("failed_to_start_dicom_scp_on_startup", error=str(exc))

    # 4. Start HL7 v2 MLLP listener
    if config.hl7_enabled:
        try:
            await hl7_server.start()
        except Exception as exc:
            logger.error("failed_to_start_hl7_server_on_startup", error=str(exc))

    # 5. Start auto-push if configured via environment variables
    if config.auto_push_ae and config.auto_push_sec > 0:
        scp_service.start_auto_push(
            target_ae_title=config.auto_push_ae,
            interval_sec=config.auto_push_sec,
            target_host=config.auto_push_host,
            target_port=config.auto_push_port,
        )
        logger.info(
            "dicom_auto_push_started_on_startup",
            ae_title=config.auto_push_ae,
            host=config.auto_push_host,
            port=config.auto_push_port,
            interval_sec=config.auto_push_sec,
        )

    yield

    logger.info("app_stopping", app_name=config.app_name)
    # Stop background services
    scp_service.stop_auto_push()
    mwl_service.stop_auto_generation()
    scp_service.stop()
    if hl7_server.is_running:
        await hl7_server.stop()


def cors_options(origins: str) -> dict:
    """Return the CORS origin settings. Credentials are allowed only for origins that are named."""
    allowed = [origin.strip().rstrip("/") for origin in origins.split(",") if origin.strip()]
    return {"allow_origins": allowed, "allow_credentials": "*" not in allowed}


app = FastAPI(
    title=config.app_name,
    version=config.app_version,
    description="FastAPI service for mock DICOM objects, DICOM SCP, and DICOMweb QIDO/WADO services.",
    lifespan=lifespan,
)

# Enable CORS for browser-based DICOM viewers and tools
app.add_middleware(
    CORSMiddleware,
    **cors_options(config.cors_origins),
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
)


@app.exception_handler(DicomWebError)
async def dicomweb_error_handler(request: Request, exc: DicomWebError) -> JSONResponse:
    """Log why a DICOMweb request was refused and report it to the client."""
    logger.warning("dicomweb_request_refused", path=request.url.path, status=exc.status_code, reason=exc.detail)
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.middleware("http")
async def log_request_details(request: Request, call_next):
    """Log incoming HTTP requests with method, path, query, and Accept header."""
    accept_header = request.headers.get("accept")
    logger.info(
        "http_request_received",
        method=request.method,
        path=request.url.path,
        query=str(request.url.query) if request.url.query else None,
        accept=accept_header,
    )
    return await call_next(request)


app.include_router(router)
app.include_router(dicomweb_router)
app.include_router(mcp_router)
app.include_router(hl7_router)
app.include_router(fhir_router)


def main() -> None:
    """Run FastAPI server via Uvicorn."""
    logger.info(STARTUP_NOTICE)
    logger.info("starting_uvicorn_server", host=config.host, port=config.port)
    uvicorn.run(
        "dicom_py_mock_server.main:app",
        host=config.host,
        port=config.port,
        reload=False,
    )


if __name__ == "__main__":
    main()
