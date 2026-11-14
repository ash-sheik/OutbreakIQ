
"""Strict validation of deterministic claims and record-level lineage."""

import re
from collections import defaultdict
from decimal import Decimal

from app.models.investigation_brief import (
    AlertEvidencePayload,
    InvestigationBriefResponse,
)
from app.analytics.investigation_brief_assembler import (
    build_numerical_evidence,
    build_source_references,
)
from app.analytics.investigation_brief_evidence import (
    EvidenceLineageError,
    _iso_week_start,
)


class InvestigationBriefValidationError(ValueError):
    """Raised when a brief contains unsupported facts or references."""


NUMBER_WORD_PATTERN = re.compile(
    r"\b(zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|"
    r"twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|"
    r"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|"
    r"thousand|million|billion|first|second|third|fourth|fifth|sixth|"
    r"seventh|eighth|ninth|tenth|eleventh|twelfth|once|twice|thrice|"
    r"single|double|triple|half|quarter|dozen)\b",
    re.IGNORECASE,
)

# May is excluded because it is also a common English modal verb.
MONTH_NAME_PATTERN = re.compile(
    r"\b("
    r"january|february|march|april|june|"
    r"july|august|september|october|november|december"
    r")\b",
    re.IGNORECASE,
)

MAY_CALENDAR_PATTERN = re.compile(
    r"\b(?:"
    r"in|during|by|before|after|early|late|mid|"
    r"throughout|since|until"
    r")\s+may\b"
    r"|"
    r"\bmay\s+\d{1,2}\b"
    r"|"
    r"\bmay\s+\d{4}\b",
    re.IGNORECASE,
)

CAUSAL_SPECULATION_PATTERN = re.compile(
    r"\b("
    r"potential\s+(contributors|causes|explanations)|"
    r"possible\s+(contributors|causes|reasons|explanations)|"
    r"contributing\s+factors|"
    r"may\s+be\s+due\s+to|"
    r"might\s+be\s+due\s+to|"
    r"could\s+be\s+due\s+to|"
    r"may\s+be\s+caused\s+by|"
    r"might\s+be\s+caused\s+by|"
    r"could\s+be\s+caused\s+by|"
    r"caused\s+by|"
    r"because\s+of|"
    r"as\s+a\s+result\s+of|"
    r"attributed\s+to|"
    r"may\s+reflect|"
    r"might\s+reflect|"
    r"could\s+reflect|"
    r"may\s+explain|"
    r"might\s+explain|"
    r"could\s+explain|"
    r"may\s+be\s+linked\s+to|"
    r"might\s+be\s+linked\s+to|"
    r"could\s+be\s+linked\s+to|"
    r"may\s+be\s+associated\s+with|"
    r"might\s+be\s+associated\s+with|"
    r"could\s+be\s+associated\s+with|"
    r"seasonal\s+patterns|"
    r"health[\s-]seeking\s+behavior|"
    r"health[\s-]seeking\s+behaviour|"
    r"reporting\s+practices|"
    r"water[\s-]supply\s+(disruptions|issues)|"
    r"local\s+events"
    r")\b",
    re.IGNORECASE,
)


def _contains_numeric_content(
    text: str,
    trusted_terms: list[str] | None = None,
) -> bool:
    normalized = text

    for term in sorted(trusted_terms or [], key=len, reverse=True):
        if term:
            normalized = re.sub(
                re.escape(term),
                " ",
                normalized,
                flags=re.IGNORECASE,
            )

    return bool(
        re.search(r"\d", normalized)
        or NUMBER_WORD_PATTERN.search(normalized)
    )


def _contains_calendar_date(text: str) -> bool:
    """Detect calendar references without treating 'may' as a month."""

    return bool(
        MONTH_NAME_PATTERN.search(text)
        or MAY_CALENDAR_PATTERN.search(text)
    )


def _contains_causal_speculation(text: str) -> bool:
    """Detect common unsupported causal or speculative explanations."""

    return bool(CAUSAL_SPECULATION_PATTERN.search(text))


def _validate_narrative(
    response: InvestigationBriefResponse,
    payload: AlertEvidencePayload,
) -> None:
    trusted_terms = [
        payload.disease,
        payload.state,
        payload.district,
    ]

    fields = {
        "observations": response.observations,
        "comparison_period": [response.comparison_period],
        "explanation": [response.explanation],
        "verification_steps": response.verification_steps,
    }

    for field_name, values in fields.items():
        for value in values:
            if _contains_numeric_content(value, trusted_terms):
                raise InvestigationBriefValidationError(
                    f"Numerical content is not allowed in the "
                    f"'{field_name}' narrative field."
                )

            if _contains_calendar_date(value):
                raise InvestigationBriefValidationError(
                    f"Calendar dates are not allowed in the "
                    f"'{field_name}' narrative field."
                )

    if _contains_causal_speculation(response.explanation):
        raise InvestigationBriefValidationError(
            "Unsupported causal or speculative explanations are not "
            "allowed in the explanation narrative field."
        )


def _validate_source_record_integrity(
    payload: AlertEvidencePayload,
) -> None:
    """Validate basic identity and count integrity for every source row."""

    for record in payload.source_records:
        if record.record_id < 1:
            raise InvestigationBriefValidationError(
                "Source records must have positive record IDs."
            )

        if not record.unique_id or not record.unique_id.strip():
            raise InvestigationBriefValidationError(
                f"Source record {record.record_id} has an invalid unique_id."
            )

        if record.cases < 0 or record.deaths < 0:
            raise InvestigationBriefValidationError(
                f"Source record {record.record_id} contains a negative count."
            )

        if record.source_page is not None and record.source_page < 1:
            raise InvestigationBriefValidationError(
                f"Source record {record.record_id} has an invalid source page."
            )

        if (
            record.source_table_number is not None
            and record.source_table_number < 1
        ):
            raise InvestigationBriefValidationError(
                f"Source record {record.record_id} has an invalid source table number."
            )


def _validate_lineage_snapshot(
    payload: AlertEvidencePayload,
) -> None:
    if not payload.lineage_verified:
        raise InvestigationBriefValidationError(
            "Source-record lineage has not been verified."
        )

    if not payload.source_records or not payload.baseline_weeks:
        raise InvestigationBriefValidationError(
            "Verified source records or baseline weeks are missing."
        )

    if (
        payload.reporting_period_start.weekday() != 0
        or (
            payload.reporting_period_end
            - payload.reporting_period_start
        ).days != 6
    ):
        raise InvestigationBriefValidationError(
            "The alert reporting period is not a Monday-to-Sunday week."
        )

    _validate_source_record_integrity(payload)

    all_ids = [
        item.record_id
        for item in payload.source_records
    ]

    if len(all_ids) != len(set(all_ids)):
        raise InvestigationBriefValidationError(
            "Duplicate source record IDs are present."
        )

    all_evidence_ids = [
        item.evidence_id
        for item in payload.evidence
    ]

    if len(all_evidence_ids) != len(set(all_evidence_ids)):
        raise InvestigationBriefValidationError(
            "Duplicate evidence IDs are present in the alert snapshot."
        )

    evidence_by_id = {
        item.evidence_id: item
        for item in payload.evidence
    }

    historical_evidence_ids = {
        item.evidence_id
        for item in payload.evidence
        if item.evidence_type == "historical_week"
    }

    baseline_evidence_ids = [
        item.evidence_id
        for item in payload.baseline_weeks
    ]

    if len(baseline_evidence_ids) != len(set(baseline_evidence_ids)):
        raise InvestigationBriefValidationError(
            "Duplicate baseline evidence IDs are present."
        )

    if historical_evidence_ids != set(baseline_evidence_ids):
        raise InvestigationBriefValidationError(
            "Baseline week metadata does not map exactly to "
            "historical-week evidence."
        )

    if len(payload.baseline_weeks) != payload.history_periods:
        raise InvestigationBriefValidationError(
            "Baseline week count does not match history_periods."
        )

    baseline_labels = [
        item.reporting_week
        for item in payload.baseline_weeks
    ]

    if len(baseline_labels) != len(set(baseline_labels)):
        raise InvestigationBriefValidationError(
            "Duplicate baseline reporting weeks are present."
        )

    current_iso = payload.reporting_period_start.isocalendar()
    current_week = f"{current_iso.year}-W{current_iso.week:02d}"

    grouped = defaultdict(list)

    for record in payload.source_records:
        actual_iso = record.reporting_date.isocalendar()
        actual_week = f"{actual_iso.year}-W{actual_iso.week:02d}"

        if actual_week != record.reporting_week:
            raise InvestigationBriefValidationError(
                f"Record {record.record_id} has an inconsistent "
                "reporting_week."
            )

        grouped[
            (record.evidence_role, record.reporting_week)
        ].append(record)

    current_records = grouped.get(
        ("current_observation", current_week),
        [],
    )

    if any(
        item.evidence_id is not None
        for item in current_records
    ):
        raise InvestigationBriefValidationError(
            "Current source records must not cite historical "
            "evidence IDs."
        )

    if (
        not current_records
        or sum(item.cases for item in current_records)
        != payload.observed_value
    ):
        raise InvestigationBriefValidationError(
            "Current-observation source records do not match "
            "observed_value."
        )

    if any(
        not payload.reporting_period_start
        <= item.reporting_date
        <= payload.reporting_period_end
        for item in current_records
    ):
        raise InvestigationBriefValidationError(
            "A current-observation source record is outside "
            "the alert period."
        )

    baseline_totals = []
    expected_baseline_record_ids = set()

    for week in payload.baseline_weeks:
        if week.evidence_id not in evidence_by_id:
            raise InvestigationBriefValidationError(
                f"Unknown baseline evidence ID: {week.evidence_id}"
            )

        evidence_item = evidence_by_id[week.evidence_id]

        if evidence_item.evidence_type != "historical_week":
            raise InvestigationBriefValidationError(
                f"Baseline evidence ID {week.evidence_id} is not "
                "a historical_week item."
            )

        try:
            week_start = _iso_week_start(week.reporting_week)
        except (EvidenceLineageError, ValueError) as exc:
            raise InvestigationBriefValidationError(
                f"Invalid baseline reporting week: {week.reporting_week}."
            ) from exc

        if week_start >= payload.reporting_period_start:
            raise InvestigationBriefValidationError(
                "A baseline week is not earlier than the current week."
            )

        records = grouped.get(
            ("historical_baseline", week.reporting_week),
            [],
        )

        # Older snapshots may have no evidence_id on historical records.
        # Preserve compatibility only when every record in that week has None.
        # If IDs are present, every record must match the exact evidence item.
        record_evidence_ids = {
            item.evidence_id
            for item in records
        }

        if (
            record_evidence_ids != {None}
            and record_evidence_ids != {week.evidence_id}
        ):
            raise InvestigationBriefValidationError(
                f"Source records for {week.reporting_week} cite "
                "the wrong historical evidence ID."
            )

        if (
            not records
            or sum(item.cases for item in records)
            != week.expected_cases
        ):
            raise InvestigationBriefValidationError(
                f"Source records do not reconcile to baseline "
                f"week {week.reporting_week}."
            )

        week_end = week_start.fromordinal(
            week_start.toordinal() + 6
        )

        if any(
            not week_start <= item.reporting_date <= week_end
            for item in records
        ):
            raise InvestigationBriefValidationError(
                f"A source record is outside baseline week "
                f"{week.reporting_week}."
            )

        expected_baseline_record_ids.update(
            item.record_id
            for item in records
        )
        baseline_totals.append(week.expected_cases)

    allowed_group_keys = {
        ("current_observation", current_week)
    } | {
        ("historical_baseline", item.reporting_week)
        for item in payload.baseline_weeks
    }

    if set(grouped) != allowed_group_keys:
        raise InvestigationBriefValidationError(
            "The source snapshot contains records outside "
            "the alert and baseline weeks."
        )

    actual_baseline_record_ids = {
        item.record_id
        for item in payload.source_records
        if item.evidence_role == "historical_baseline"
    }

    if actual_baseline_record_ids != expected_baseline_record_ids:
        raise InvestigationBriefValidationError(
            "Historical source-record coverage is inconsistent."
        )

    expected_baseline = (
        Decimal(sum(baseline_totals))
        / Decimal(len(baseline_totals))
    )

    if (
        abs(expected_baseline - payload.baseline_value)
        > Decimal("0.0001")
    ):
        raise InvestigationBriefValidationError(
            "Baseline source records do not match baseline_value."
        )

    calculated_change = (
        Decimal(payload.observed_value) - expected_baseline
    )

    if (
        abs(calculated_change - payload.absolute_change)
        > Decimal("0.0001")
    ):
        raise InvestigationBriefValidationError(
            "Alert absolute_change does not match its source facts."
        )

    if (
        expected_baseline == 0
        or payload.percentage_change is None
    ):
        raise InvestigationBriefValidationError(
            "A valid non-zero baseline and percentage_change are required."
        )

    calculated_percentage = (
        calculated_change / expected_baseline
    ) * Decimal("100")

    if (
        abs(calculated_percentage - payload.percentage_change)
        > Decimal("0.0001")
    ):
        raise InvestigationBriefValidationError(
            "Alert percentage_change does not match its source facts."
        )


def validate_investigation_brief(
    response: InvestigationBriefResponse,
    payload: AlertEvidencePayload,
) -> InvestigationBriefResponse:
    """Validate narrative text, deterministic facts, IDs, references and limitations."""

    _validate_lineage_snapshot(payload)
    _validate_narrative(response, payload)

    expected_claims = build_numerical_evidence(payload)

    if response.numerical_evidence != expected_claims:
        expected_by_ref = {
            item.fact_reference: item
            for item in expected_claims
        }

        actual_by_ref = {
            item.fact_reference: item
            for item in response.numerical_evidence
        }

        for reference, actual in actual_by_ref.items():
            expected = expected_by_ref.get(reference)

            if expected is None:
                raise InvestigationBriefValidationError(
                    f"Unsupported numerical fact reference: {reference}"
                )

            if actual.value != expected.value:
                raise InvestigationBriefValidationError(
                    f"Numerical value mismatch for {reference}."
                )

            if actual.unit != expected.unit:
                raise InvestigationBriefValidationError(
                    f"Incorrect unit for {reference}: "
                    f"expected {expected.unit!r}, got {actual.unit!r}."
                )

            if actual.evidence_ids != expected.evidence_ids:
                raise InvestigationBriefValidationError(
                    f"Evidence IDs do not support {reference}."
                )

            if actual.record_ids != expected.record_ids:
                raise InvestigationBriefValidationError(
                    f"Source record IDs do not support {reference}."
                )

        missing = set(expected_by_ref) - set(actual_by_ref)

        if missing:
            raise InvestigationBriefValidationError(
                "Missing required numerical claims: "
                f"{', '.join(sorted(missing))}."
            )

        raise InvestigationBriefValidationError(
            "Numerical claims do not match the deterministic "
            "evidence snapshot."
        )

    expected_source_refs = build_source_references(payload)

    if response.source_references != expected_source_refs:
        raise InvestigationBriefValidationError(
            "Source references must exactly match the stored "
            "historical-week evidence."
        )

    if response.source_record_references != payload.source_records:
        raise InvestigationBriefValidationError(
            "Source-record references must exactly match the "
            "verified outbreak records."
        )

    if response.limitations != payload.limitations:
        raise InvestigationBriefValidationError(
            "Data-quality limitations must exactly match the "
            "stored alert limitations."
        )

    return response
