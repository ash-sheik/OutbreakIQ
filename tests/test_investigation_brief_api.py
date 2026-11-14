
from datetime import date, datetime
from decimal import Decimal
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.analytics.investigation_brief_service import (
    InvestigationBriefServiceError,
)
from app.analytics.investigation_brief_prompt import PROMPT_VERSION
from app.groq_client import GROQ_MODEL
from app.models.investigation_brief import (
    AlertEvidencePayload,
    InvestigationBriefRecord,
    InvestigationBriefResponse,
)

client = TestClient(app)


@pytest.fixture
def brief_record():
    evidence_payload = AlertEvidencePayload(
        alert_id=7,
        rule_id="case_increase_v1",
        rule_version=1,
        disease="Acute Diarrheal Disease",
        state="Odisha",
        district="Balangir",
        reporting_period_start=date(2024, 8, 26),
        reporting_period_end=date(2024, 9, 1),
        observed_value=Decimal("133"),
        baseline_value=Decimal("60.625"),
        absolute_change=Decimal("72.375"),
        percentage_change=Decimal("119.3814"),
        threshold=Decimal("50"),
        history_periods=8,
        interpretation="Analytical finding requiring verification",
        limitations=["Historical evidence requires verification"],
        lineage_verified=True,
    )

    brief_response = InvestigationBriefResponse(
        observations=[
            "The observed value is above the historical average."
        ],
        comparison_period="Selected historical weeks",
        numerical_evidence=[
            {
                "metric": "Observed cases",
                "value": Decimal("133"),
                "unit": "cases",
                "fact_reference": "observed_value",
                "evidence_ids": [],
                "record_ids": [1854],
            }
        ],
        explanation="The cause has not been established.",
        verification_steps=[
            "Verify the reported records with the relevant surveillance team."
        ],
        source_references=[
            {
                "evidence_id": 41,
                "record_id": None,
                "description": "Historical baseline evidence",
                "record_ids": [1776, 1777],
            }
        ],
        limitations=["Source-document page metadata is unavailable."],
    )

    return InvestigationBriefRecord(
        brief_id=6,
        alert_id=7,
        status="generated",
        model_name=GROQ_MODEL,
        prompt_version=PROMPT_VERSION,
        evidence_payload=evidence_payload,
        brief_response=brief_response,
        failure_details=None,
        attempt_count=1,
        created_at=datetime(2026, 11, 13, 16, 30),
        updated_at=datetime(2026, 11, 13, 16, 35),
        generated_at=datetime(2026, 11, 13, 16, 35),
    )


def test_generate_investigation_brief_success(brief_record):
    with patch(
        "app.main.generate_brief_for_alert",
        return_value=brief_record,
    ) as mock_generate:
        response = client.post(
            "/alerts/7/investigation-brief"
        )

    assert response.status_code == 200
    assert response.json()["brief_id"] == 6
    assert response.json()["alert_id"] == 7
    assert response.json()["status"] == "generated"
    assert response.json()["model_name"] == GROQ_MODEL
    assert response.json()["prompt_version"] == PROMPT_VERSION

    mock_generate.assert_called_once_with(7)


def test_generate_investigation_brief_rejects_non_positive_id():
    response = client.post(
        "/alerts/0/investigation-brief"
    )

    assert response.status_code == 422


def test_generate_investigation_brief_alert_not_found():
    with patch(
        "app.main.generate_brief_for_alert",
        side_effect=InvestigationBriefServiceError(
            "Alert not found"
        ),
    ):
        response = client.post(
            "/alerts/999/investigation-brief"
        )

    assert response.status_code == 404
    assert response.json() == {"detail": "Alert not found"}


def test_generate_investigation_brief_conflict():
    with patch(
        "app.main.generate_brief_for_alert",
        side_effect=InvestigationBriefServiceError(
            "Brief is already pending"
        ),
    ):
        response = client.post(
            "/alerts/7/investigation-brief"
        )

    assert response.status_code == 409


def test_generate_investigation_brief_provider_error():
    with patch(
        "app.main.generate_brief_for_alert",
        side_effect=InvestigationBriefServiceError(
            "Generation provider failed"
        ),
    ):
        response = client.post(
            "/alerts/7/investigation-brief"
        )

    assert response.status_code == 502


def test_get_investigation_brief_success(brief_record):
    with patch(
        "app.main.get_brief_by_id",
        return_value=brief_record.model_dump(mode="json"),
    ) as mock_get:
        response = client.get(
            "/investigation-briefs/6"
        )

    assert response.status_code == 200
    assert response.json()["brief_id"] == 6
    assert response.json()["status"] == "generated"
    assert response.json()["brief_response"]["observations"]

    mock_get.assert_called_once_with(6)


def test_get_investigation_brief_not_found():
    with patch(
        "app.main.get_brief_by_id",
        return_value=None,
    ) as mock_get:
        response = client.get(
            "/investigation-briefs/999"
        )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Investigation brief not found"
    }

    mock_get.assert_called_once_with(999)


def test_get_investigation_brief_rejects_non_positive_id():
    response = client.get(
        "/investigation-briefs/0"
    )

    assert response.status_code == 422


def test_retry_investigation_brief_success(brief_record):
    failed_record = brief_record.model_copy(
        update={
            "status": "failed",
            "brief_response": None,
            "failure_details": "Previous generation failed",
            "generated_at": None,
        }
    )

    with (
        patch(
            "app.main.get_brief_by_id",
            return_value=failed_record.model_dump(mode="json"),
        ),
        patch(
            "app.main.generate_brief_for_alert",
            return_value=brief_record,
        ) as mock_generate,
    ):
        response = client.post(
            "/investigation-briefs/6/retry"
        )

    assert response.status_code == 200
    assert response.json()["brief_id"] == 6
    assert response.json()["status"] == "generated"

    mock_generate.assert_called_once_with(
        alert_id=7,
        retry_failed=True,
    )


def test_retry_investigation_brief_not_found():
    with patch(
        "app.main.get_brief_by_id",
        return_value=None,
    ) as mock_get:
        response = client.post(
            "/investigation-briefs/999/retry"
        )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Investigation brief not found"
    }

    mock_get.assert_called_once_with(999)


def test_retry_investigation_brief_rejects_non_positive_id():
    response = client.post(
        "/investigation-briefs/0/retry"
    )

    assert response.status_code == 422


def test_retry_investigation_brief_rejects_wrong_model(
    brief_record,
):
    incompatible_record = brief_record.model_dump(mode="json")
    incompatible_record["model_name"] = "historical-gemini-model"

    with patch(
        "app.main.get_brief_by_id",
        return_value=incompatible_record,
    ):
        response = client.post(
            "/investigation-briefs/6/retry"
        )

    assert response.status_code == 409


def test_retry_investigation_brief_rejects_wrong_prompt_version(
    brief_record,
):
    incompatible_record = brief_record.model_dump(mode="json")
    incompatible_record["prompt_version"] = "old-prompt-version"

    with patch(
        "app.main.get_brief_by_id",
        return_value=incompatible_record,
    ):
        response = client.post(
            "/investigation-briefs/6/retry"
        )

    assert response.status_code == 409


def test_retry_investigation_brief_service_conflict(
    brief_record,
):
    failed_record = brief_record.model_copy(
        update={
            "status": "failed",
            "brief_response": None,
            "failure_details": "Previous generation failed",
            "generated_at": None,
        }
    )

    with (
        patch(
            "app.main.get_brief_by_id",
            return_value=failed_record.model_dump(mode="json"),
        ),
        patch(
            "app.main.generate_brief_for_alert",
            side_effect=InvestigationBriefServiceError(
                "The brief cannot be claimed"
            ),
        ),
    ):
        response = client.post(
            "/investigation-briefs/6/retry"
        )

    assert response.status_code == 409


@pytest.mark.parametrize("status", ["generated", "pending"])
def test_retry_investigation_brief_rejects_non_failed_status(
    brief_record,
    status,
):
    existing_record = brief_record.model_dump(mode="json")
    existing_record["status"] = status

    with (
        patch(
            "app.main.get_brief_by_id",
            return_value=existing_record,
        ),
        patch(
            "app.main.generate_brief_for_alert",
        ) as mock_generate,
    ):
        response = client.post(
            "/investigation-briefs/6/retry"
        )

    assert response.status_code == 409
    assert response.json() == {
        "detail": "Only failed investigation briefs can be retried."
    }

    mock_generate.assert_not_called()
