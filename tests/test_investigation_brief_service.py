
from datetime import date, datetime
from decimal import Decimal
from unittest.mock import patch

import pytest

from app.analytics import investigation_brief_service as service
from app.analytics.investigation_brief_assembler import assemble_investigation_brief
from app.analytics.investigation_brief_evidence import EvidenceLineageError
from app.analytics.investigation_brief_prompt import PROMPT_VERSION
from app.models.investigation_brief import (
    AlertEvidencePayload,
    BaselineWeekEvidence,
    InvestigationBriefNarrative,
    OutbreakSourceRecord,
)


def make_payload():
    historical = [
        {
            "evidence_id": i,
            "record_id": None,
            "evidence_type": "historical_week",
            "evidence_description": f"Baseline week {week}: 10 cases",
        }
        for i, week in enumerate(("2024-W31", "2024-W32"), start=1)
    ]

    historical.append(
        {
            "evidence_id": 3,
            "record_id": None,
            "evidence_type": "data_quality_limitation",
            "evidence_description": "Missing-date records are excluded.",
        }
    )

    return AlertEvidencePayload(
        alert_id=101,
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
        evidence=historical,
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


def make_alert():
    payload = make_payload()

    return {
        "alert_id": payload.alert_id,
        "rule_id": payload.rule_id,
        "rule_version": payload.rule_version,
        "disease": payload.disease,
        "state": payload.state,
        "district": payload.district,
        "reporting_period_start": payload.reporting_period_start,
        "reporting_period_end": payload.reporting_period_end,
        "observed_value": payload.observed_value,
        "baseline_value": payload.baseline_value,
        "absolute_change": payload.absolute_change,
        "percentage_change": payload.percentage_change,
        "threshold": payload.threshold,
        "history_periods": payload.history_periods,
        "interpretation": payload.interpretation,
        "evidence": [
            item.model_dump()
            for item in payload.evidence
        ],
    }


def make_narrative():
    return InvestigationBriefNarrative(
        observations=[
            "The current reporting period shows an elevated signal compared with the historical pattern."
        ],
        comparison_period=(
            "The current reporting week compared with the preceding "
            "available reporting weeks."
        ),
        explanation=(
            "The signal requires verification and does not establish "
            "an outbreak or its cause."
        ),
        verification_steps=[
            "Confirm submitted reports with the district surveillance team."
        ],
    )


def make_db_record(
    brief_id,
    payload,
    status,
    response=None,
    attempt_count=0,
):
    return {
        "brief_id": brief_id,
        "alert_id": payload.alert_id,
        "status": status,
        "model_name": "openai/gpt-oss-120b",
        "prompt_version": PROMPT_VERSION,
        "evidence_payload": payload.model_dump(mode="json"),
        "brief_response": (
            response.model_dump(mode="json")
            if response
            else None
        ),
        "failure_details": None,
        "attempt_count": attempt_count,
        "created_at": datetime(2026, 11, 10),
        "updated_at": datetime(2026, 11, 10),
        "generated_at": (
            datetime(2026, 11, 10)
            if response
            else None
        ),
    }


def test_successful_generation_uses_verified_snapshot_and_deterministic_assembly():
    payload = make_payload()
    narrative = make_narrative()
    final_response = assemble_investigation_brief(narrative, payload)

    pending = make_db_record(
        501,
        payload,
        "pending",
        attempt_count=0,
    )
    generated = make_db_record(
        501,
        payload,
        "generated",
        final_response,
        attempt_count=1,
    )

    with (
        patch.object(service, "get_brief_by_alert", return_value=None),
        patch.object(service, "get_alert_by_id", return_value=make_alert()),
        patch.object(
            service,
            "enrich_payload_with_source_lineage",
            return_value=payload,
        ) as enrich,
        patch.object(
            service,
            "create_pending_brief",
            return_value=501,
        ) as create,
        patch.object(
            service,
            "get_brief_by_id",
            side_effect=[pending, generated],
        ),
        patch.object(service, "mark_brief_attempt") as mark_attempt,
        patch.object(
            service,
            "generate_with_groq",
            return_value=narrative,
        ) as generate,
        patch.object(service, "mark_brief_generated") as mark_generated,
    ):
        result = service.generate_brief_for_alert(101)

    assert result.status == "generated"
    assert result.brief_id == 501

    enrich.assert_called_once()
    create.assert_called_once()
    mark_attempt.assert_called_once_with(
        501,
        retry_failed=False,
    )
    generate.assert_called_once()

    saved_response = mark_generated.call_args.args[1]

    assert saved_response["numerical_evidence"][0]["record_ids"] == [33]

    assert [
        item["record_id"]
        for item in saved_response["source_record_references"]
    ] == [31, 32, 33]


def test_failed_retry_reuses_original_source_snapshot_without_refetching():
    payload = make_payload()
    narrative = make_narrative()
    final_response = assemble_investigation_brief(narrative, payload)

    failed = make_db_record(
        501,
        payload,
        "failed",
        attempt_count=1,
    )
    generated = make_db_record(
        501,
        payload,
        "generated",
        final_response,
        attempt_count=2,
    )

    with (
        patch.object(
            service,
            "get_brief_by_alert",
            return_value=failed,
        ),
        patch.object(service, "get_alert_by_id") as get_alert,
        patch.object(
            service,
            "enrich_payload_with_source_lineage",
        ) as enrich,
        patch.object(service, "create_pending_brief") as create,
        patch.object(
            service,
            "get_brief_by_id",
            return_value=generated,
        ),
        patch.object(service, "mark_brief_attempt") as mark_attempt,
        patch.object(
            service,
            "generate_with_groq",
            return_value=narrative,
        ),
        patch.object(service, "mark_brief_generated"),
    ):
        result = service.generate_brief_for_alert(
            101,
            retry_failed=True,
        )

    assert result.status == "generated"

    get_alert.assert_not_called()
    enrich.assert_not_called()
    create.assert_not_called()

    mark_attempt.assert_called_once_with(
        501,
        retry_failed=True,
    )


def test_generation_stops_when_source_lineage_cannot_be_reconciled():
    with (
        patch.object(
            service,
            "get_brief_by_alert",
            return_value=None,
        ),
        patch.object(
            service,
            "get_alert_by_id",
            return_value=make_alert(),
        ),
        patch.object(
            service,
            "enrich_payload_with_source_lineage",
            side_effect=EvidenceLineageError("source total mismatch"),
        ),
        patch.object(service, "create_pending_brief") as create,
    ):
        with pytest.raises(
            service.InvestigationBriefServiceError,
            match="source total mismatch",
        ):
            service.generate_brief_for_alert(101)

    create.assert_not_called()


@pytest.mark.parametrize(
    "status",
    ["generated", "pending"],
)
def test_retry_rejects_non_failed_brief(status):
    payload = make_payload()

    record = make_db_record(
        501,
        payload,
        status,
        attempt_count=1,
    )

    with (
        patch.object(
            service,
            "get_brief_by_alert",
            return_value=record,
        ),
        patch.object(service, "generate_with_groq") as generate,
    ):
        with pytest.raises(
            service.InvestigationBriefServiceError,
            match="Only failed investigation briefs can be retried",
        ):
            service.generate_brief_for_alert(
                101,
                retry_failed=True,
            )

    generate.assert_not_called()


def test_missing_percentage_change_stops_before_pending_record_creation():
    alert = make_alert()
    alert["percentage_change"] = None

    payload_without_percentage = make_payload().model_copy(
        update={"percentage_change": None}
    )

    with (
        patch.object(
            service,
            "get_brief_by_alert",
            return_value=None,
        ),
        patch.object(
            service,
            "get_alert_by_id",
            return_value=alert,
        ),
        patch.object(
            service,
            "enrich_payload_with_source_lineage",
            return_value=payload_without_percentage,
        ),
        patch.object(service, "create_pending_brief") as create,
        patch.object(service, "generate_with_groq") as generate,
    ):
        with pytest.raises(
            service.InvestigationBriefServiceError,
            match="valid percentage change",
        ):
            service.generate_brief_for_alert(101)

    create.assert_not_called()
    generate.assert_not_called()


def test_generation_stops_when_attempt_cannot_be_claimed():
    payload = make_payload()

    pending = make_db_record(
        501,
        payload,
        "pending",
        attempt_count=0,
    )

    with (
        patch.object(
            service,
            "get_brief_by_alert",
            return_value=pending,
        ),
        patch.object(
            service,
            "mark_brief_attempt",
            return_value=False,
        ),
        patch.object(service, "generate_with_groq") as generate,
    ):
        with pytest.raises(
            service.InvestigationBriefServiceError,
            match="already pending or its state changed",
        ):
            service.generate_brief_for_alert(101)

    generate.assert_not_called()
