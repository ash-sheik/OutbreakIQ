
from datetime import date
from decimal import Decimal

from app.analytics.investigation_brief_assembler import (
    assemble_investigation_brief,
)
from app.analytics.investigation_brief_validator import (
    validate_investigation_brief,
)
from app.models.investigation_brief import (
    AlertEvidencePayload,
    BaselineWeekEvidence,
    InvestigationBriefNarrative,
    OutbreakSourceRecord,
)


def make_payload():
    evidence = [
        {
            "evidence_id": 1,
            "evidence_type": "historical_week",
            "record_id": None,
            "evidence_description": "Baseline week 2024-W31: 10 cases",
        },
        {
            "evidence_id": 2,
            "evidence_type": "historical_week",
            "record_id": None,
            "evidence_description": "Baseline week 2024-W32: 10 cases",
        },
        {
            "evidence_id": 3,
            "evidence_type": "data_quality_limitation",
            "record_id": None,
            "evidence_description": "Missing-date records are excluded.",
        },
    ]

    return AlertEvidencePayload(
        alert_id=9,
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
        evidence=evidence,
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


def make_narrative():
    return InvestigationBriefNarrative(
        observations=[
            "The current reporting period shows an increase relative to the recent historical pattern."
        ],
        comparison_period=(
            "The current reporting week is compared with the preceding available reporting weeks."
        ),
        explanation=(
            "The observed signal warrants verification and does not establish an outbreak or its cause."
        ),
        verification_steps=[
            "Confirm the submitted weekly reports with the district surveillance team."
        ],
    )


def test_assembler_creates_numerical_facts_and_references_deterministically():
    payload = make_payload()
    response = assemble_investigation_brief(make_narrative(), payload)

    claims = {
        item.fact_reference: item
        for item in response.numerical_evidence
    }

    assert claims["alert.observed_value"].value == Decimal("18")
    assert claims["alert.observed_value"].record_ids == [33]
    assert claims["alert.baseline_value"].record_ids == [31, 32]
    assert claims["alert.threshold"].unit == "%"
    assert claims["alert.percentage_change"].unit == "%"
    assert response.limitations == payload.limitations
    assert [
        item.record_id
        for item in response.source_record_references
    ] == [31, 32, 33]


def test_historical_source_references_map_to_their_evidence_ids():
    payload = make_payload()
    payload.source_records[0].evidence_id = 1
    payload.source_records[1].evidence_id = 2

    response = assemble_investigation_brief(make_narrative(), payload)

    references = {
        item.evidence_id: item
        for item in response.source_references
    }

    assert references[1].record_ids == [31]
    assert references[2].record_ids == [32]


def test_deterministically_assembled_brief_passes_validator():
    payload = make_payload()
    response = assemble_investigation_brief(make_narrative(), payload)

    assert validate_investigation_brief(response, payload) == response


def test_validator_rejects_wrong_unit_for_percentage_threshold():
    payload = make_payload()
    response = assemble_investigation_brief(make_narrative(), payload)

    threshold = next(
        item
        for item in response.numerical_evidence
        if item.fact_reference == "alert.threshold"
    )
    threshold.unit = "cases"

    try:
        validate_investigation_brief(response, payload)
    except ValueError as exc:
        assert "Incorrect unit" in str(exc)
    else:
        raise AssertionError("Incorrect numerical unit was accepted")


def test_validator_rejects_wrong_source_record_id():
    payload = make_payload()
    response = assemble_investigation_brief(make_narrative(), payload)
    response.source_record_references[0].record_id = 999

    try:
        validate_investigation_brief(response, payload)
    except ValueError as exc:
        assert (
            "Source record IDs" in str(exc)
            or "Source-record references" in str(exc)
        )
    else:
        raise AssertionError("Incorrect source record reference was accepted")


def test_validator_rejects_numeric_content_in_narrative():
    payload = make_payload()
    narrative = make_narrative()
    narrative.explanation = "There were 18 cases reported."

    response = assemble_investigation_brief(narrative, payload)

    try:
        validate_investigation_brief(response, payload)
    except ValueError as exc:
        assert "Numerical content" in str(exc)
    else:
        raise AssertionError("Numerical narrative content was accepted")
