
from datetime import date
from decimal import Decimal

from app.analytics.investigation_brief_prompt import (
    PROMPT_VERSION,
    SYSTEM_INSTRUCTION,
    _build_qualitative_comparison_context,
    build_investigation_brief_prompt,
)
from app.models.investigation_brief import (
    AlertEvidencePayload,
    BaselineWeekEvidence,
    OutbreakSourceRecord,
)


def make_payload(
    *,
    lineage_verified=True,
    include_baseline=True,
    include_source_records=True,
    current_cases=133,
    historical_totals=(55, 65, 76),
):
    evidence = [
        {
            "evidence_id": 34,
            "record_id": None,
            "evidence_type": "historical_week",
            "evidence_description": "Baseline week 2024-W34: 55 cases",
        }
    ]

    baseline_weeks = (
        [
            BaselineWeekEvidence(
                reporting_week=f"2024-W{week}",
                expected_cases=cases,
                evidence_id=34 + index,
            )
            for index, (week, cases) in enumerate(
                zip((32, 33, 34), historical_totals)
            )
        ]
        if include_baseline
        else []
    )

    source_records = (
        [
            OutbreakSourceRecord(
                record_id=777,
                unique_id="RECORD-777",
                reporting_date=date(2024, 8, 27),
                reporting_week="2024-W35",
                cases=current_cases,
                deaths=2,
                evidence_role="current_observation",
            )
        ]
        if include_source_records
        else []
    )

    return AlertEvidencePayload(
        alert_id=101,
        rule_id="case_increase_v1",
        rule_version=1,
        disease="Acute Diarrheal Disease",
        state="Odisha",
        district="Balangir",
        reporting_period_start=date(2024, 8, 26),
        reporting_period_end=date(2024, 9, 1),
        observed_value=Decimal(str(current_cases)),
        baseline_value=Decimal("60.625"),
        absolute_change=Decimal("72.375"),
        percentage_change=Decimal("119.3814"),
        threshold=Decimal("50"),
        history_periods=8,
        interpretation="Analytical finding requiring verification",
        evidence=evidence,
        baseline_weeks=baseline_weeks,
        source_records=source_records,
        lineage_verified=lineage_verified,
    )


def test_prompt_version_is_v5():
    assert PROMPT_VERSION == "v5"


def test_system_instruction_assigns_numbers_and_references_to_backend():
    assert "only the narrative portion" in SYSTEM_INSTRUCTION
    assert "application code" in SYSTEM_INSTRUCTION
    assert "Do not produce numerical_evidence" in SYSTEM_INSTRUCTION
    assert "Do not claim that an anomaly confirms an outbreak" in SYSTEM_INSTRUCTION


def test_system_instruction_prevents_unsupported_causal_speculation():
    assert "Never speculate about causes" in SYSTEM_INSTRUCTION
    assert "unless the supplied evidence explicitly documents them" in SYSTEM_INSTRUCTION
    assert "the cause has not been established" in SYSTEM_INSTRUCTION


def test_system_instruction_restricts_calendar_references():
    assert "month names" in SYSTEM_INSTRUCTION
    assert "calendar references" in SYSTEM_INSTRUCTION


def test_system_instruction_restricts_numeric_content_in_narrative():
    assert "Do not include digits" in SYSTEM_INSTRUCTION
    assert "numerical ranges" in SYSTEM_INSTRUCTION
    assert "number words" in SYSTEM_INSTRUCTION or "number" in SYSTEM_INSTRUCTION


def test_system_instruction_requires_neutral_verification_steps():
    assert "Verification steps must be neutral investigation actions" in SYSTEM_INSTRUCTION
    assert "Do not imply that an unverified event" in SYSTEM_INSTRUCTION


def test_prompt_contains_alert_context_and_evidence():
    prompt = build_investigation_brief_prompt(make_payload())

    assert "Acute Diarrheal Disease" in prompt
    assert "Odisha" in prompt
    assert "Balangir" in prompt
    assert "percentage_change" in prompt
    assert "Baseline week 2024-W34: 55 cases" in prompt


def test_prompt_includes_qualitative_comparison_context():
    prompt = build_investigation_brief_prompt(make_payload())

    assert "QUALITATIVE COMPARISON CONTEXT:" in prompt
    assert "above every selected historical week" in prompt
    assert "above the historical average" in prompt


def test_comparison_context_identifies_current_value_above_historical_range():
    context = _build_qualitative_comparison_context(
        make_payload(current_cases=133, historical_totals=(55, 65, 76))
    )

    assert "above every selected historical week" in context
    assert "above the historical average" in context


def test_comparison_context_identifies_current_value_below_historical_range():
    context = _build_qualitative_comparison_context(
        make_payload(current_cases=20, historical_totals=(55, 65, 76))
    )

    assert "below every selected historical week" in context
    assert "below the historical average" in context


def test_comparison_context_identifies_value_within_range_above_average():
    context = _build_qualitative_comparison_context(
        make_payload(current_cases=70, historical_totals=(55, 65, 76))
    )

    assert "above the historical average" in context
    assert "within the range" in context


def test_comparison_context_identifies_value_within_range_below_average():
    context = _build_qualitative_comparison_context(
        make_payload(current_cases=60, historical_totals=(55, 65, 76))
    )

    assert "below the historical average" in context
    assert "within the range" in context


def test_comparison_context_identifies_value_equal_to_average():
    context = _build_qualitative_comparison_context(
        make_payload(current_cases=65, historical_totals=(55, 65, 75))
    )

    assert "matches the historical average" in context


def test_comparison_context_identifies_historical_variation():
    context = _build_qualitative_comparison_context(
        make_payload(historical_totals=(55, 65, 76))
    )

    assert "show variation" in context


def test_comparison_context_identifies_identical_historical_totals():
    context = _build_qualitative_comparison_context(
        make_payload(historical_totals=(55, 55, 55), current_cases=55)
    )

    assert "same recorded case total" in context


def test_prompt_does_not_send_individual_source_record_lineage_to_groq():
    prompt = build_investigation_brief_prompt(make_payload())

    assert "RECORD-777" not in prompt
    assert '"unique_id"' not in prompt
    assert '"source_records"' not in prompt
    assert '"baseline_weeks"' not in prompt
    assert '"lineage_verified"' not in prompt


def test_prompt_retains_alert_evidence_record_id_field():
    prompt = build_investigation_brief_prompt(make_payload())

    # Evidence record_id is part of the alert evidence payload.
    # This is distinct from individual outbreak source-record lineage.
    assert '"record_id": null' in prompt


def test_prompt_requires_neutral_verification_steps():
    prompt = build_investigation_brief_prompt(make_payload())

    assert "practical, neutral checks" in prompt
    assert "Do not suggest possible causes" in prompt
    assert "Present these as actions to investigate" in prompt


def test_unverified_lineage_returns_cautious_comparison_context():
    context = _build_qualitative_comparison_context(
        make_payload(lineage_verified=False)
    )

    assert "No verified record-level comparison context is available" in context
    assert "Do not make claims" in context


def test_missing_baseline_returns_cautious_comparison_context():
    context = _build_qualitative_comparison_context(
        make_payload(include_baseline=False)
    )

    assert "Verified historical comparison data is unavailable" in context
    assert "Describe the comparison cautiously" in context


def test_missing_source_records_returns_cautious_comparison_context():
    context = _build_qualitative_comparison_context(
        make_payload(include_source_records=False)
    )

    assert "Verified historical comparison data is unavailable" in context


def test_missing_current_observation_records_returns_cautious_context():
    payload = make_payload()
    payload.source_records = [
        OutbreakSourceRecord(
            record_id=888,
            unique_id="HIST-888",
            reporting_date=date(2024, 8, 20),
            reporting_week="2024-W34",
            cases=55,
            deaths=0,
            evidence_role="historical_baseline",
            evidence_id=34,
        )
    ]

    context = _build_qualitative_comparison_context(payload)

    assert "No verified current-observation source records are available" in context
    assert "Do not make a qualitative comparison" in context


def test_prompt_includes_cautious_context_when_lineage_is_unverified():
    prompt = build_investigation_brief_prompt(
        make_payload(lineage_verified=False)
    )

    assert "No verified record-level comparison context is available" in prompt


def test_prompt_includes_cautious_context_when_baseline_is_missing():
    prompt = build_investigation_brief_prompt(
        make_payload(include_baseline=False)
    )

    assert "Verified historical comparison data is unavailable" in prompt


def test_prompt_includes_cautious_context_when_source_records_are_missing():
    prompt = build_investigation_brief_prompt(
        make_payload(include_source_records=False)
    )

    assert "Verified historical comparison data is unavailable" in prompt


def test_prompt_requests_only_four_narrative_fields():
    prompt = build_investigation_brief_prompt(make_payload())

    assert "- observations:" in prompt
    assert "- comparison_period:" in prompt
    assert "- explanation:" in prompt
    assert "- verification_steps:" in prompt


def test_prompt_excludes_deterministic_output_fields():
    prompt = build_investigation_brief_prompt(make_payload())

    assert "Do not return numerical values, numerical_evidence" in prompt
    assert "source references, record IDs, or limitations" in prompt
