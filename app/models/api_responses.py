"""Pydantic response schemas for the OutbreakIQ API."""

from datetime import date

from pydantic import BaseModel

from app.models.trend import TrendFilters, TrendPoint


class OutbreakRecordResponse(BaseModel):
    """A persisted outbreak record returned by the database."""

    record_id: int | None = None
    unique_id: str
    state: str
    district: str
    disease: str
    cases: int
    deaths: int
    outbreak_start_date: date
    reporting_date: date | None = None
    status: str
    comments: str | None = None
    data_quality_note: str | None = None
    source_pdf_file: str | None = None
    source_week: int | None = None
    source_page: int | None = None
    source_table_number: int | None = None
    source_id: int | None = None
    ingestion_run_id: int | None = None


class PaginatedOutbreakResponse(BaseModel):
    """Filtered and paginated outbreak records."""

    total_records: int
    outbreaks: list[OutbreakRecordResponse]
    limit: int
    offset: int


class TrendAnalysisResponse(BaseModel):
    """Weekly trend observations and the filters used to calculate them."""

    filters: TrendFilters
    total_points: int
    points: list[TrendPoint]
