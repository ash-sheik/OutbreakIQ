
from datetime import date
from decimal import Decimal

import pytest

from app.analytics.investigation_brief_assembler import (
    assemble_investigation_brief,
)
from app.analytics.investigation_brief_validator import (
    InvestigationBriefValidationError,
    validate_investigation_brief,
)
from app.models.investigation_brief import (
    AlertEvidencePayload,
    BaselineWeekEvidence,
    InvestigationBriefNarrative,
    OutbreakSourceRecord,
)


@pytest.fixture
def payload():
    return AlertEvidencePayload(
        alert_id=5,
        rule_id="case_increase_v1",
        rule_version=1,
        disease="Dengue",
        state="Kerala",
        district="Kasaragod",
        reporting_period_start=date(2024, 8, 12),
        reporting_period_end=date(2024, 8, 18),
        observed_value=Decimal("18"),
        baseline_value=Decimal("10"),
        absolute_change=Decimal("8"),
        percentage_change=Decimal("80"),
        threshold=Decimal("50"),
        history_periods=2,
        interpretation="Analytical finding requiring verification",
        evidence=[
            {
                "evidence_id": 1,
                "record_id": None,
                "evidence_type": "historical_week",
                "evidence_description": "Baseline week 2024-W31: 10 cases",
            },
            {
                "evidence_id": 2,
                "record_id": None,
                "evidence_type": "historical_week",
                "evidence_description": "Baseline week 2024-W32: 10 cases",
            },
            {
                "evidence_id": 3,
                "record_id": None,
                "evidence_type": "data_quality_limitation",
                "evidence_description": "Missing-date records are excluded.",
            },
        ],
        limitations=["Missing-date records are excluded."],
        baseline_weeks=[
            BaselineWeekEvidence(
                reporting_week="2024-W31",
                expected_cases=10,
                evidence_id=1,
            ),
            BaselineWeekEvidence(
                reporting_week="2024-W32",
                expected_cases=10,
                evidence_id=2,
            ),
        ],
        source_records=[
            OutbreakSourceRecord(
                record_id=31,
                unique_id="H-31",
                reporting_date=date(2024, 7, 30),
                reporting_week="2024-W31",
                cases=10,
                deaths=0,
                evidence_role="historical_baseline",
            ),
            OutbreakSourceRecord(
                record_id=32,
                unique_id="H-32",
                reporting_date=date(2024, 8, 6),
                reporting_week="2024-W32",
                cases=10,
                deaths=0,
                evidence_role="historical_baseline",
            ),
            OutbreakSourceRecord(
                record_id=33,
                unique_id="C-33",
                reporting_date=date(2024, 8, 13),
                reporting_week="2024-W33",
                cases=18,
                deaths=1,
                evidence_role="current_observation",
            ),
        ],
        lineage_verified=True,
    )


@pytest.fixture
def response(payload):
    narrative = InvestigationBriefNarrative(
        observations=[
            "The reporting period shows an elevated surveillance signal."
        ],
        comparison_period=(
            "The current reporting week is compared with "
            "preceding available reporting weeks."
        ),
        explanation=(
            "The signal requires verification and does not "
            "confirm an outbreak."
        ),
        verification_steps=[
            "Verify submitted reports with district surveillance officials."
        ],
    )

    return assemble_investigation_brief(narrative, payload)


def test_valid_deterministic_brief_passes(response, payload):
    assert validate_investigation_brief(response, payload) == response


def test_wrong_unit_is_rejected(response, payload):
    claim = next(
        item
        for item in response.numerical_evidence
        if item.fact_reference == "alert.threshold"
    )
    claim.unit = "cases"

    with pytest.raises(
        InvestigationBriefValidationError,
        match="Incorrect unit",
    ):
        validate_investigation_brief(response, payload)


def test_wrong_value_is_rejected(response, payload):
    response.numerical_evidence[0].value = Decimal("99")

    with pytest.raises(
        InvestigationBriefValidationError,
        match="Numerical value mismatch",
    ):
        validate_investigation_brief(response, payload)


def test_wrong_record_id_is_rejected(response, payload):
    response.numerical_evidence[0].record_ids = [999]

    with pytest.raises(
        InvestigationBriefValidationError,
        match="Source record IDs",
    ):
        validate_investigation_brief(response, payload)


def test_missing_source_reference_is_rejected(response, payload):
    response.source_references = []

    with pytest.raises(
        InvestigationBriefValidationError,
        match="Source references",
    ):
        validate_investigation_brief(response, payload)


def test_unverified_snapshot_is_rejected(response, payload):
    payload.lineage_verified = False

    with pytest.raises(
        InvestigationBriefValidationError,
        match="not been verified",
    ):
        validate_investigation_brief(response, payload)


def test_missing_limitation_is_rejected(response, payload):
    response.limitations = []

    with pytest.raises(
        InvestigationBriefValidationError,
        match="limitations",
    ):
        validate_investigation_brief(response, payload)


def test_numeric_narrative_is_rejected(response, payload):
    response.explanation = "The report contained 18 cases."

    with pytest.raises(
        InvestigationBriefValidationError,
        match="Numerical content",
    ):
        validate_investigation_brief(response, payload)


def test_calendar_month_in_narrative_is_rejected(response, payload):
    response.comparison_period = (
        "The current observation from August is compared "
        "with earlier reporting weeks."
    )

    with pytest.raises(
        InvestigationBriefValidationError,
        match="Calendar dates",
    ):
        validate_investigation_brief(response, payload)


def test_unsupported_potential_contributors_are_rejected(
    response,
    payload,
):
    response.explanation = (
        "Potential contributors might include seasonal patterns "
        "and changes in reporting practices."
    )

    with pytest.raises(
        InvestigationBriefValidationError,
        match="Unsupported causal or speculative explanations",
    ):
        validate_investigation_brief(response, payload)


def test_unsupported_causal_claim_is_rejected(response, payload):
    response.explanation = (
        "The increase may be due to changes in local conditions."
    )

    with pytest.raises(
        InvestigationBriefValidationError,
        match="Unsupported causal or speculative explanations",
    ):
        validate_investigation_brief(response, payload)


def test_neutral_cause_verification_step_is_allowed(response, payload):
    response.verification_steps = [
        "Check whether any local environmental changes "
        "require further investigation."
    ]

    assert validate_investigation_brief(response, payload) == response


def test_unestablished_cause_statement_is_allowed(response, payload):
    response.explanation = (
        "The observed signal requires verification. "
        "Its cause has not been established by the available evidence."
    )

    assert validate_investigation_brief(response, payload) == response


def test_duplicate_baseline_reporting_week_is_rejected(payload, response):
    payload.baseline_weeks[1].reporting_week = "2024-W31"

    with pytest.raises(
        InvestigationBriefValidationError,
        match="Duplicate baseline reporting weeks",
    ):
        validate_investigation_brief(response, payload)


def test_duplicate_baseline_evidence_id_is_rejected(payload, response):
    payload.baseline_weeks[1].evidence_id = 1

    with pytest.raises(
        InvestigationBriefValidationError,
        match="Duplicate baseline evidence IDs",
    ):
        validate_investigation_brief(response, payload)


def test_duplicate_alert_evidence_id_is_rejected(payload, response):
    payload.evidence[1].evidence_id = 1

    with pytest.raises(
        InvestigationBriefValidationError,
        match="Duplicate evidence IDs",
    ):
        validate_investigation_brief(response, payload)


def test_negative_source_case_count_is_rejected(payload, response):
    payload.source_records[0].cases = -1

    with pytest.raises(
        InvestigationBriefValidationError,
        match="negative count",
    ):
        validate_investigation_brief(response, payload)


def test_negative_source_death_count_is_rejected(payload, response):
    payload.source_records[0].deaths = -1

    with pytest.raises(
        InvestigationBriefValidationError,
        match="negative count",
    ):
        validate_investigation_brief(response, payload)


def test_blank_source_unique_id_is_rejected(payload, response):
    payload.source_records[0].unique_id = "   "

    with pytest.raises(
        InvestigationBriefValidationError,
        match="invalid unique_id",
    ):
        validate_investigation_brief(response, payload)


def test_nonpositive_source_page_is_rejected(payload, response):
    payload.source_records[0].source_page = 0

    with pytest.raises(
        InvestigationBriefValidationError,
        match="invalid source page",
    ):
        validate_investigation_brief(response, payload)


def test_nonpositive_source_table_number_is_rejected(payload, response):
    payload.source_records[0].source_table_number = 0

    with pytest.raises(
        InvestigationBriefValidationError,
        match="invalid source table number",
    ):
        validate_investigation_brief(response, payload)


def test_legacy_historical_records_without_evidence_ids_remain_valid(
    response,
    payload,
):
    for record in payload.source_records:
        if record.evidence_role == "historical_baseline":
            record.evidence_id = None

    response = assemble_investigation_brief(
        InvestigationBriefNarrative(
            observations=["The reporting period shows an elevated signal."],
            comparison_period="The current week is compared with earlier weeks.",
            explanation="The signal requires verification.",
            verification_steps=["Verify the submitted reports."],
        ),
        payload,
    )

    assert validate_investigation_brief(response, payload) == response


def test_mixed_legacy_and_linked_evidence_ids_are_rejected(
    response,
    payload,
):
    # The first record is a legacy record without an evidence ID.
    # Add a second record in the SAME baseline week with a linked ID.
    mixed_record = payload.source_records[0].model_copy(
        update={
            "record_id": 34,
            "unique_id": "H-34",
            "cases": 0,
            "deaths": 0,
            "evidence_id": 1,
        }
    )
    payload.source_records.append(mixed_record)

    with pytest.raises(
        InvestigationBriefValidationError,
        match="wrong historical evidence ID",
    ):
        validate_investigation_brief(response, payload)

def test_invalid_baseline_iso_week_is_rejected(payload, response):
    payload.baseline_weeks[0].reporting_week = "2024-W99"

    with pytest.raises(
        InvestigationBriefValidationError,
        match="Invalid baseline reporting week",
    ):
        validate_investigation_brief(response, payload)
