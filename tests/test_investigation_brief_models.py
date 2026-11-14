
from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.models.investigation_brief import (
    AlertEvidencePayload,
    InvestigationBriefResponse,
    InvestigationBriefRecord,
)


@pytest.fixture
def valid_evidence_payload():
    return {
        "alert_id": 1,
        "rule_id": "case_increase_v1",
        "rule_version": 1,
        "disease": "Acute Diarrheal Disease",
        "state": "Odisha",
        "district": "Balangir",
        "reporting_period_start": date(2024, 7, 15),
        "reporting_period_end": date(2024, 7, 21),
        "observed_value": Decimal("100"),
        "baseline_value": Decimal("50"),
        "absolute_change": Decimal("50"),
        "percentage_change": Decimal("100"),
        "threshold": Decimal("50"),
        "history_periods": 4,
        "interpretation": "Analytical finding requiring verification",
        "evidence": [
            {
                "evidence_id": 10,
                "record_id": None,
                "evidence_type": "historical_week",
                "evidence_description": "Baseline week: 50 cases",
            }
        ],
        "limitations": ["Reporting gaps may affect interpretation."],
    }


@pytest.fixture
def valid_brief_response():
    return {
        "observations": [
            "The observed case count is higher than the historical baseline."
        ],
        "comparison_period": "Previous four available observations",
        "numerical_evidence": [
            {
                "metric": "observed_cases",
                "value": "100",
                "unit": "cases",
                "fact_reference": "alert.observed_value",
                "evidence_ids": [10],
            }
        ],
        "explanation": (
            "The observed value is 100 cases compared with a "
            "historical baseline of 50 cases."
        ),
        "verification_steps": [
            "Verify the latest reporting figures with the district."
        ],
        "source_references": [
            {
                "evidence_id": 10,
                "record_id": None,
                "description": "Historical baseline evidence",
            }
        ],
        "limitations": ["Reporting gaps may affect interpretation."],
    }


def test_valid_evidence_payload(valid_evidence_payload):
    payload = AlertEvidencePayload.model_validate(
        valid_evidence_payload
    )

    assert payload.alert_id == 1
    assert payload.observed_value == Decimal("100")
    assert len(payload.evidence) == 1


def test_valid_investigation_brief_response(valid_brief_response):
    response = InvestigationBriefResponse.model_validate(
        valid_brief_response
    )

    assert len(response.observations) == 1
    assert response.numerical_evidence[0].value == Decimal("100")
    assert response.source_references[0].evidence_id == 10


def test_missing_required_response_field(valid_brief_response):
    invalid_response = valid_brief_response.copy()
    del invalid_response["explanation"]

    with pytest.raises(ValidationError):
        InvestigationBriefResponse.model_validate(invalid_response)


def test_unexpected_response_field_is_rejected(valid_brief_response):
    invalid_response = {
        **valid_brief_response,
        "unsupported_field": "unexpected value",
    }

    with pytest.raises(ValidationError):
        InvestigationBriefResponse.model_validate(invalid_response)


def test_invalid_brief_status_is_rejected():
    with pytest.raises(ValidationError):
        InvestigationBriefRecord.model_validate({
            "brief_id": 1,
            "alert_id": 1,
            "status": "completed",
            "model_name": "test-model",
            "prompt_version": "v1",
            "evidence_payload": {},
            "attempt_count": 0,
            "created_at": "2026-11-05T10:00:00",
            "updated_at": "2026-11-05T10:00:00",
        })
