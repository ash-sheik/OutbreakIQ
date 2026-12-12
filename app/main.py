"""Main FastAPI application for OutbreakIQ."""

import csv
import io
import json
import logging
import time
from pydantic import ValidationError

from datetime import date

from fastapi import (
    FastAPI,
    HTTPException,
    UploadFile,
    File,
    Query,
    Request,
)
from fastapi.responses import JSONResponse
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware

import mysql.connector
from mysql.connector import IntegrityError

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Log all incoming requests with timing information."""

    async def dispatch(self, request: Request, call_next):
        start_time = time.time()
        response = await call_next(request)
        process_time = time.time() - start_time

        logger.info(
            f"{request.method} {request.url.path} - "
            f"Status: {response.status_code} - "
            f"Duration: {process_time:.3f}s"
        )

        # Add security headers
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

        return response


# =============================================================
# MODELS
# =============================================================

from app.models.outbreak import Outbreak
from app.models.trend import TrendFilters
from app.models.investigation_brief import InvestigationBriefRecord
from app.models.api_responses import (
    OutbreakRecordResponse,
    PaginatedOutbreakResponse,
    TrendAnalysisResponse,
)


# =============================================================
# INGESTION
# =============================================================

from app.ingestion.outbreak_parser import parse_outbreaks_with_errors
from app.ingestion.csv_reader import normalize_outbreak_csv_records

from app.ingestion.mysql_importer import (
    import_outbreaks_from_csv,
    import_validated_outbreaks,
)

from app.ingestion.import_report import save_import_report
from app.ingestion.pipeline import ingest_csv_bytes
from app.ingestion.upload_utils import read_csv_upload


# =============================================================
# ANALYTICS
# =============================================================

from app.analytics.trends import calculate_trends
from app.analytics.anomaly_rules import AnomalyRule
from app.analytics.anomaly_service import run_anomaly_analysis

from app.analytics.investigation_brief_service import (
    generate_brief_for_alert,
    InvestigationBriefServiceError,
)

from app.analytics.investigation_brief_prompt import PROMPT_VERSION

# Groq replaces Gemini as the active generation provider.
from app.groq_client import GROQ_MODEL


# =============================================================
# REPOSITORIES
# =============================================================

from app.repositories.outbreak_repository import (
    save_outbreak,
    get_all_outbreaks,
    get_filtered_outbreaks,
    get_outbreak_by_id,
)

from app.repositories.anomaly_alert_repository import (
    list_alerts,
    get_alert_by_id,
)

from app.repositories.ingestion_audit_repository import (
    get_ingestion_run,
)

from app.repositories.investigation_brief_repository import (
    get_brief_by_id,
)

from app.database import check_database_connection


# =============================================================
# INITIALIZE APPLICATION
# =============================================================

app = FastAPI(
    title="OutbreakIQ",
    description="AI-Powered Disease Surveillance Engine",
    version="1.0.0",
)

# Production middleware
app.add_middleware(RequestLoggingMiddleware)

# Enable CORS for dashboard and future integrations
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure appropriately for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# =============================================================
# HOME AND HEALTH
# =============================================================

@app.get("/")
def home():
    return {
        "application": "OutbreakIQ",
        "message": "Welcome to OutbreakIQ!",
        "status": "running",
    }


@app.get("/health")
def health_check():
    """Report service health, including live database connectivity."""

    database = check_database_connection()

    return {
        "status": (
            "healthy" if database["status"] == "up" else "degraded"
        ),
        "service": "OutbreakIQ API",
        "database": database["status"],
        "database_error": database["error"],
    }


@app.exception_handler(mysql.connector.Error)
async def database_error_handler(request, error):
    """Translate unhandled database failures into a consistent API contract.

    A non-duplicate IntegrityError means the database is reachable but
    rejected the data, so it stays a 500 instead of a misleading 503.
    Every other database error is treated as an availability failure.
    """

    if (
        isinstance(error, IntegrityError)
        and error.errno != 1062
    ):
        return JSONResponse(
            status_code=500,
            content={
                "detail": (
                    "A database constraint was violated. "
                    "The request could not be completed."
                )
            },
        )

    return JSONResponse(
        status_code=503,
        content={
            "detail": (
                "The database is currently unavailable. "
                "Please try again later."
            )
        },
    )


# =============================================================
# MODULE 03 - TREND ANALYSIS
# =============================================================

@app.get(
    "/analytics/trends",
    response_model=TrendAnalysisResponse,
    response_model_exclude_unset=True,
)
def get_trends(
    disease: str | None = None,
    state: str | None = None,
    district: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    lookback_periods: int = Query(default=8, ge=1, le=52),
    minimum_baseline_periods: int = Query(default=4, ge=1, le=52),
):
    """Return weekly observations with an explainable trailing baseline."""

    try:
        filters = TrendFilters(
            disease=disease,
            state=state,
            district=district,
            date_from=date_from,
            date_to=date_to,
            lookback_periods=lookback_periods,
            minimum_baseline_periods=minimum_baseline_periods,
        )
    except ValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    trend_points = calculate_trends(filters)

    return {
        "filters": filters.model_dump(mode="json"),
        "total_points": len(trend_points),
        "points": trend_points,
    }


# =============================================================
# MODULE 01 - CSV INGESTION AND AUDIT
# =============================================================

@app.post("/ingestion-runs/csv", status_code=201)
async def start_csv_ingestion_run(
    file: UploadFile = File(...),
    source_url: str | None = None,
    reporting_period: str | None = None,
):
    """Upload CSV data and retain source and run audit history."""

    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(
            status_code=400,
            detail="Only CSV files are allowed",
        )

    try:
        result = ingest_csv_bytes(
            content=await read_csv_upload(file),
            filename=file.filename,
            source_url=source_url,
            reporting_period=reporting_period,
        )

    except UnicodeDecodeError as error:
        raise HTTPException(
            status_code=400,
            detail="CSV file must use UTF-8 encoding",
        ) from error

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error),
        ) from error

    finally:
        await file.close()

    return result


@app.get("/ingestion-runs/{run_id}")
def get_csv_ingestion_run(run_id: int):
    """Retrieve one completed or failed ingestion run."""

    ingestion_run = get_ingestion_run(run_id)

    if ingestion_run is None:
        raise HTTPException(
            status_code=404,
            detail="Ingestion run not found",
        )

    return ingestion_run


# =============================================================
# OUTBREAK MANAGEMENT
# =============================================================

@app.post("/outbreaks", status_code=201)
def create_outbreak(outbreak: Outbreak):

    try:
        saved_id = save_outbreak(outbreak)

    except IntegrityError as error:

        if error.errno == 1062:
            raise HTTPException(
                status_code=409,
                detail="Outbreak ID already exists",
            ) from error

        raise

    return {
        "message": "Outbreak saved successfully",
        "unique_id": saved_id,
        "outbreak": outbreak.model_dump(
            mode="json",
            exclude_none=True,
        ),
    }


@app.get(
    "/outbreaks",
    response_model=PaginatedOutbreakResponse,
    response_model_exclude_unset=True,
)
def list_outbreaks(
    disease: str | None = None,
    state: str | None = None,
    district: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    """Return filtered and paginated outbreak records."""

    if (
        date_from is not None
        and date_to is not None
        and date_from > date_to
    ):
        raise HTTPException(
            status_code=422,
            detail="date_from must be earlier than or equal to date_to",
        )

    outbreaks, total_records = get_filtered_outbreaks(
        disease=disease,
        state=state,
        district=district,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )

    return {
        "total_records": total_records,
        "outbreaks": outbreaks,
        "limit": limit,
        "offset": offset,
    }


@app.get(
    "/outbreaks/{unique_id:path}",
    response_model=OutbreakRecordResponse,
    response_model_exclude_unset=True,
)
def get_single_outbreak(unique_id: str):

    outbreak = get_outbreak_by_id(unique_id)

    if outbreak is None:
        raise HTTPException(
            status_code=404,
            detail="Outbreak not found",
        )

    return outbreak


# =============================================================
# CSV IMPORT
# =============================================================

@app.post("/outbreaks/import-csv")
def import_csv_outbreaks():
    """Import outbreak records from the sample CSV file."""

    file_path = "data/sample_outbreaks.csv"

    results = import_outbreaks_from_csv(file_path)

    report = save_import_report(
        source_filename=file_path,
        total_records=(
            results["imported"]
            + results["duplicates"]
            + results["invalid"]
            + results["failed"]
        ),
        import_summary=results,
        validation_errors=[
            error
            for error in results["errors"]
            if "errors" in error
        ],
    )

    return {
        "message": "CSV import completed",
        "summary": results,
        "import_report": report,
    }


# =============================================================
# CSV UPLOAD - VALIDATION ONLY
# =============================================================

@app.post("/outbreaks/upload-csv")
async def upload_outbreak_csv(file: UploadFile = File(...)):
    """
    Upload a CSV file and preview its records.

    No database changes are made.
    """
    try:
        content = await read_csv_upload(file)
        decoded_content = content.decode("utf-8-sig")

        reader = csv.DictReader(io.StringIO(decoded_content))

        records = normalize_outbreak_csv_records(list(reader))

        if not records:
            raise HTTPException(
                status_code=400,
                detail="CSV file is empty or contains no data records",
            )

        required_columns = {
            "unique_id",
            "state",
            "district",
            "disease",
            "cases",
            "deaths",
            "outbreak_start_date",
            "reporting_date",
            "status",
        }

        actual_columns = set(records[0])
        missing_columns = required_columns - actual_columns

        if missing_columns:
            raise HTTPException(
                status_code=400,
                detail={
                    "message": "CSV is missing required columns",
                    "missing_columns": sorted(missing_columns),
                },
            )

    except UnicodeDecodeError as error:
        raise HTTPException(
            status_code=400,
            detail="CSV file must use UTF-8 encoding",
        ) from error

    finally:
        await file.close()

    valid_outbreaks, invalid_records = parse_outbreaks_with_errors(records)

    return {
        "message": "CSV uploaded and validated successfully",
        "filename": file.filename,
        "total_records": len(records),
        "valid_records": len(valid_outbreaks),
        "invalid_records": len(invalid_records),
        "validation_errors": invalid_records,
        "preview": records[:3],
    }


# =============================================================
# CSV UPLOAD AND IMPORT
# =============================================================

@app.post("/outbreaks/upload-and-import")
async def upload_and_import_outbreaks(file: UploadFile = File(...)):
    """
    Upload a CSV file, validate records,
    and import valid outbreaks into MySQL.
    """

    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(
            status_code=400,
            detail="Only CSV files are allowed",
        )

    try:
        content = await read_csv_upload(file)
        decoded_content = content.decode("utf-8-sig")

        reader = csv.DictReader(io.StringIO(decoded_content))

        records = normalize_outbreak_csv_records(list(reader))

        if not records:
            raise HTTPException(
                status_code=400,
                detail="CSV file is empty or contains no data records",
            )

        required_columns = {
            "unique_id",
            "state",
            "district",
            "disease",
            "cases",
            "deaths",
            "outbreak_start_date",
            "reporting_date",
            "status",
        }

        missing_columns = required_columns - set(records[0])

        if missing_columns:
            raise HTTPException(
                status_code=400,
                detail={
                    "message": "CSV is missing required columns",
                    "missing_columns": sorted(missing_columns),
                },
            )

    except UnicodeDecodeError as error:
        raise HTTPException(
            status_code=400,
            detail="CSV file must use UTF-8 encoding",
        ) from error

    finally:
        await file.close()

    valid_outbreaks, invalid_records = parse_outbreaks_with_errors(records)

    import_results = import_validated_outbreaks(valid_outbreaks)

    report = save_import_report(
        source_filename=file.filename,
        total_records=len(records),
        import_summary=import_results,
        validation_errors=invalid_records,
    )

    return {
        "message": "CSV import completed",
        "filename": file.filename,
        "total_records": len(records),
        "valid_records": len(valid_outbreaks),
        "invalid_records": len(invalid_records),
        "import_summary": import_results,
        "validation_errors": invalid_records,
        "import_report": report,
    }


# =============================================================
# MODULE 04 - ANOMALY DETECTION
# =============================================================

@app.post("/analysis/run")
def run_analysis(
    filters: TrendFilters,
    percentage_change_threshold: float = Query(
        default=50.0,
        ge=0,
    ),
):
    """Run explainable anomaly detection for the selected filters."""

    rule = AnomalyRule(
        minimum_history_periods=filters.minimum_baseline_periods,
        percentage_change_threshold=percentage_change_threshold,
    )

    try:
        return run_anomaly_analysis(
            filters=filters,
            rule=rule,
        )

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error),
        ) from error


@app.get("/alerts")
def get_alerts(
    disease: str | None = None,
    state: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    """List alerts with optional filters and pagination."""

    return {
        "alerts": list_alerts(
            disease=disease,
            state=state,
            limit=limit,
            offset=offset,
        ),
        "limit": limit,
        "offset": offset,
    }


@app.get("/alerts/{alert_id}")
def get_alert(alert_id: int):
    """Retrieve one alert with its supporting evidence."""

    if alert_id < 1:
        raise HTTPException(
            status_code=422,
            detail="alert_id must be a positive integer",
        )

    alert = get_alert_by_id(alert_id)

    if alert is None:
        raise HTTPException(
            status_code=404,
            detail="Alert not found",
        )

    return alert


# =============================================================
# MODULE 06 - INVESTIGATION BRIEFS
# =============================================================

def _format_investigation_brief(
    record: dict,
) -> InvestigationBriefRecord:
    """Convert a database brief record into a validated response."""

    normalized = dict(record)

    if isinstance(normalized["evidence_payload"], str):
        normalized["evidence_payload"] = json.loads(
            normalized["evidence_payload"]
        )

    if isinstance(normalized.get("brief_response"), str):
        normalized["brief_response"] = json.loads(
            normalized["brief_response"]
        )

    return InvestigationBriefRecord.model_validate(normalized)


def _raise_investigation_brief_http_error(
    error: InvestigationBriefServiceError,
):
    """Convert investigation brief service categories to HTTP errors."""

    status_codes = {
        "not_found": 404,
        "conflict": 409,
        "invalid_evidence": 422,
        "generation_failed": 502,
        "internal_error": 500,
    }

    status_code = status_codes.get(error.category, 500)

    raise HTTPException(
        status_code=status_code,
        detail=str(error),
    ) from error


# -------------------------------------------------------------
# Generate investigation brief
# -------------------------------------------------------------

@app.post("/alerts/{alert_id}/investigation-brief")
def create_investigation_brief(alert_id: int):
    """Generate an AI-powered investigation brief for an alert."""

    if alert_id < 1:
        raise HTTPException(
            status_code=422,
            detail="alert_id must be a positive integer",
        )

    try:
        result = generate_brief_for_alert(alert_id)

        return result.model_dump(mode="json")

    except InvestigationBriefServiceError as error:
        _raise_investigation_brief_http_error(error)


# -------------------------------------------------------------
# Retrieve investigation brief
# -------------------------------------------------------------

@app.get("/investigation-briefs/{brief_id}")
def get_investigation_brief(brief_id: int):
    """Retrieve a stored investigation brief."""

    if brief_id < 1:
        raise HTTPException(
            status_code=422,
            detail="brief_id must be a positive integer",
        )

    record = get_brief_by_id(brief_id)

    if record is None:
        raise HTTPException(
            status_code=404,
            detail="Investigation brief not found",
        )

    return _format_investigation_brief(
        record
    ).model_dump(mode="json")


# -------------------------------------------------------------
# Retry failed investigation brief
# -------------------------------------------------------------

@app.post("/investigation-briefs/{brief_id}/retry")
def retry_investigation_brief(brief_id: int):
    """
    Retry a previously failed investigation brief.

    Only failed briefs using the active model and prompt version
    can be retried.
    """

    if brief_id < 1:
        raise HTTPException(
            status_code=422,
            detail="brief_id must be a positive integer",
        )

    record = get_brief_by_id(brief_id)

    if record is None:
        raise HTTPException(
            status_code=404,
            detail="Investigation brief not found",
        )

    # Only failed briefs are eligible for retry.
    if record["status"] != "failed":
        raise HTTPException(
            status_code=409,
            detail="Only failed investigation briefs can be retried.",
        )

    # Historical briefs using another model or prompt remain retrievable,
    # but cannot be retried using the active configuration.
    if (
        record["model_name"] != GROQ_MODEL
        or record["prompt_version"] != PROMPT_VERSION
    ):
        raise HTTPException(
            status_code=409,
            detail=(
                "The stored brief uses a different model or prompt "
                "version. A new brief version is required."
            ),
        )

    try:
        result = generate_brief_for_alert(
            alert_id=record["alert_id"],
            retry_failed=True,
        )

        return result.model_dump(mode="json")

    except InvestigationBriefServiceError as error:
        _raise_investigation_brief_http_error(error)
