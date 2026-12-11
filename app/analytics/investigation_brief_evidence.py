"""Build and reconcile record-level source lineage for Module 06 briefs."""

import re
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP

from app.models.investigation_brief import (
    AlertEvidencePayload,
    BaselineWeekEvidence,
    OutbreakSourceRecord,
)
from app.repositories.investigation_brief_source_repository import (
    get_outbreak_records_for_period,
)


_BASELINE_DESCRIPTION = re.compile(
    r"^Baseline week (?P<week>\d{4}-W\d{2}): (?P<cases>\d+) cases$"
)
_TOLERANCE = Decimal("0.0001")
_FOUR_PLACES = Decimal("0.0001")


class EvidenceLineageError(ValueError):
    """Raised when stored alert facts cannot be reconciled to source rows."""


def _as_date(value) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def _as_decimal(value) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _optional_int(value, field_name: str, record_id: int) -> int | None:
    """Convert optional source metadata to an integer without inventing values.

    Fractional values (e.g. 12.5) and booleans are rejected rather than
    silently coerced, because ``int(12.5)`` truncates and ``int(True)``
    yields 1 — either would launder corrupted lineage metadata into a
    snapshot we present as verified.
    """

    if value is None:
        return None

    if isinstance(value, bool):
        raise EvidenceLineageError(
            f"Source outbreak record {record_id} has an invalid {field_name}."
        )

    if isinstance(value, int):
        return value

    if isinstance(value, (float, Decimal)):
        if value == int(value):
            return int(value)
        raise EvidenceLineageError(
            f"Source outbreak record {record_id} has an invalid {field_name}."
        )

    try:
        return int(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise EvidenceLineageError(
            f"Source outbreak record {record_id} has an invalid {field_name}."
        ) from exc


def _iso_week_start(label: str) -> date:
    match = re.fullmatch(r"(?P<year>\d{4})-W(?P<week>\d{2})", label)
    if not match:
        raise EvidenceLineageError(
            f"Historical evidence contains an invalid reporting week: {label!r}."
        )
    try:
        return date.fromisocalendar(
            int(match.group("year")),
            int(match.group("week")),
            1,
        )
    except ValueError as exc:
        raise EvidenceLineageError(
            f"Historical evidence contains an invalid ISO week: {label!r}."
        ) from exc


def _baseline_weeks(payload: AlertEvidencePayload) -> list[BaselineWeekEvidence]:
    items = [
        item for item in payload.evidence
        if item.evidence_type == "historical_week"
    ]
    weeks: list[BaselineWeekEvidence] = []

    for item in items:
        match = _BASELINE_DESCRIPTION.fullmatch(
            item.evidence_description.strip()
        )
        if not match:
            raise EvidenceLineageError(
                "A historical-week evidence description could not be parsed. "
                "Expected the stored Module 04 format 'Baseline week YYYY-Www: N cases'."
            )
        weeks.append(
            BaselineWeekEvidence(
                reporting_week=match.group("week"),
                expected_cases=int(match.group("cases")),
                evidence_id=item.evidence_id,
            )
        )

    if len(weeks) != payload.history_periods:
        raise EvidenceLineageError(
            "The number of stored historical-week evidence rows does not match "
            "the alert's history_periods value. Regenerate the anomaly alert "
            "before creating a v3 investigation brief."
        )

    labels = [item.reporting_week for item in weeks]
    if len(labels) != len(set(labels)):
        raise EvidenceLineageError(
            "Historical-week evidence contains duplicate weeks."
        )

    current_week = payload.reporting_period_start.isocalendar()
    current_label = f"{current_week.year}-W{current_week.week:02d}"
    if current_label in labels:
        raise EvidenceLineageError(
            "The current reporting week also appears in baseline evidence."
        )

    return sorted(
        weeks,
        key=lambda item: _iso_week_start(item.reporting_week),
    )


def _quantized(value: Decimal) -> Decimal:
    return value.quantize(_FOUR_PLACES, rounding=ROUND_HALF_UP)


def _normalize_rows(
    rows: list[dict],
    reporting_week: str,
    evidence_role: str,
    period_start: date,
    period_end: date,
    evidence_id: int | None = None,
) -> list[OutbreakSourceRecord]:
    normalized: list[OutbreakSourceRecord] = []

    for row in rows:
        if (
            row.get("record_id") is None
            or int(row["record_id"]) < 1
            or not row.get("unique_id")
        ):
            raise EvidenceLineageError(
                "A source outbreak row is missing a valid record_id or unique_id; "
                "record-level lineage cannot be verified."
            )

        record_id = int(row["record_id"])

        if row.get("reporting_date") is None:
            raise EvidenceLineageError(
                f"Source outbreak record {record_id} has no reporting_date."
            )

        if row.get("cases") is None or row.get("deaths") is None:
            raise EvidenceLineageError(
                f"Source outbreak record {record_id} has a missing case or death count."
            )

        reporting_date = _as_date(row["reporting_date"])

        if int(row["cases"]) < 0 or int(row["deaths"]) < 0:
            raise EvidenceLineageError(
                f"Source outbreak record {record_id} contains a negative count."
            )

        if not period_start <= reporting_date <= period_end:
            raise EvidenceLineageError(
                f"Source outbreak record {record_id} falls outside its requested week."
            )

        iso = reporting_date.isocalendar()
        actual_week = f"{iso.year}-W{iso.week:02d}"

        if actual_week != reporting_week:
            raise EvidenceLineageError(
                f"Source outbreak record {record_id} was returned for the wrong reporting week."
            )

        normalized.append(
            OutbreakSourceRecord(
                record_id=record_id,
                unique_id=str(row["unique_id"]),
                reporting_date=reporting_date,
                reporting_week=reporting_week,
                cases=int(row["cases"]),
                deaths=int(row["deaths"]),
                evidence_role=evidence_role,
                evidence_id=evidence_id,
                source_pdf_file=row.get("source_pdf_file"),
                source_page=_optional_int(
                    row.get("source_page"),
                    "source_page",
                    record_id,
                ),
                source_table_number=_optional_int(
                    row.get("source_table_number"),
                    "source_table_number",
                    record_id,
                ),
            )
        )

    if not normalized:
        raise EvidenceLineageError(
            f"No source outbreak records were found for {evidence_role} week {reporting_week}."
        )

    return normalized


def enrich_payload_with_source_lineage(
    payload: AlertEvidencePayload,
    records_query=get_outbreak_records_for_period,
) -> AlertEvidencePayload:
    """Attach source rows and verify that their weekly totals reproduce the alert.

    The returned payload is a snapshot. Retries use this stored snapshot and do
    not issue new source queries, preserving reproducibility.
    """

    period_start = payload.reporting_period_start
    period_end = payload.reporting_period_end

    if (
        period_start.weekday() != 0
        or period_end != period_start + timedelta(days=6)
    ):
        raise EvidenceLineageError(
            "The alert reporting period is not a complete Monday-to-Sunday ISO week."
        )

    iso = period_start.isocalendar()
    current_label = f"{iso.year}-W{iso.week:02d}"
    baseline_weeks = _baseline_weeks(payload)

    if any(
        _iso_week_start(item.reporting_week) >= period_start
        for item in baseline_weeks
    ):
        raise EvidenceLineageError(
            "A baseline reporting week is not earlier than the alert week."
        )

    records: list[OutbreakSourceRecord] = []

    current_rows = records_query(
        payload.disease,
        payload.state,
        payload.district,
        period_start,
        period_end,
    )

    records.extend(
        _normalize_rows(
            current_rows,
            current_label,
            "current_observation",
            period_start,
            period_end,
        )
    )

    current_total = sum(item.cases for item in records)

    if Decimal(current_total) != _as_decimal(payload.observed_value):
        raise EvidenceLineageError(
            "Current-week source records do not reconcile to the alert's observed_value "
            f"(source total {current_total}, alert value {payload.observed_value}). "
            "The source data may have changed since the alert was created."
        )

    baseline_totals: list[int] = []

    for week in baseline_weeks:
        week_start = _iso_week_start(week.reporting_week)
        week_end = week_start + timedelta(days=6)

        rows = records_query(
            payload.disease,
            payload.state,
            payload.district,
            week_start,
            week_end,
        )

        week_records = _normalize_rows(
            rows,
            week.reporting_week,
            "historical_baseline",
            week_start,
            week_end,
            evidence_id=week.evidence_id,
        )

        week_total = sum(item.cases for item in week_records)

        if week_total != week.expected_cases:
            raise EvidenceLineageError(
                f"Source records for baseline week {week.reporting_week} total "
                f"{week_total} cases, but the stored alert evidence reports "
                f"{week.expected_cases}. The source data may have changed."
            )

        baseline_totals.append(week_total)
        records.extend(week_records)

    record_ids = [item.record_id for item in records]

    if len(record_ids) != len(set(record_ids)):
        raise EvidenceLineageError(
            "A source outbreak record was assigned to multiple weeks."
        )

    baseline_mean = (
        Decimal(sum(baseline_totals)) / Decimal(len(baseline_totals))
    )
    absolute_change = Decimal(current_total) - baseline_mean

    percentage_change = (
        None
        if baseline_mean == 0
        else (absolute_change / baseline_mean) * Decimal("100")
    )

    checks = (
        (
            "baseline_value",
            _quantized(baseline_mean),
            _quantized(_as_decimal(payload.baseline_value)),
        ),
        (
            "absolute_change",
            _quantized(absolute_change),
            _quantized(_as_decimal(payload.absolute_change)),
        ),
    )

    for field, actual, expected in checks:
        if abs(actual - expected) > _TOLERANCE:
            raise EvidenceLineageError(
                f"Source records do not reconcile to alert.{field} "
                f"(source calculation {actual}, alert value {expected})."
            )

    if payload.percentage_change is None:
        raise EvidenceLineageError(
            "The alert percentage_change value is unavailable."
        )

    if percentage_change is None or abs(
        _quantized(percentage_change)
        - _quantized(_as_decimal(payload.percentage_change))
    ) > _TOLERANCE:
        raise EvidenceLineageError(
            "Source records do not reconcile to alert.percentage_change."
        )

    return payload.model_copy(
        update={
            "baseline_weeks": baseline_weeks,
            "source_records": records,
            "lineage_verified": True,
        }
    )
