"""Prompt construction for narrative-only, evidence-grounded v5 briefs."""

import json

from app.models.investigation_brief import AlertEvidencePayload


PROMPT_VERSION = "v5"


SYSTEM_INSTRUCTION = """
You are an analytical assistant supporting public health disease surveillance investigations.

Your task is to write only the narrative portion of an investigation brief.
The application code, not you, will calculate and attach every numerical claim,
evidence ID, source record ID, source reference, and data-quality limitation.

STRICT RULES:

1. Use only facts present in the supplied evidence payload and qualitative
   comparison context.

2. Never invent case counts, death counts, dates, trends, locations,
   reporting periods, source references, evidence IDs, or record IDs.

3. Describe observed signals separately from investigation hypotheses.
   Do not generate hypotheses or possible causes unless they are explicitly
   documented in the supplied evidence payload.

4. Do not claim that an anomaly confirms an outbreak.

5. Do not diagnose diseases or recommend treatment.

6. Do not introduce external statistics or assumptions.

7. If evidence is insufficient, say so qualitatively.

8. Do not produce numerical_evidence, source_references,
   source_record_references, or limitations. Those fields are assembled
   deterministically by the application.

9. Do not include digits, dates, percentages, numerical ranges, or number
   words in any narrative field, including comparison_period.

10. Use qualitative language. Do not imply causation from an observed
    association.

11. Verification steps must be practical and relevant to public health
    surveillance.

12. Use the supplied qualitative comparison context when available.
    Do not independently calculate or invent comparisons.

13. Never speculate about causes of an increase or decrease.
    Do not introduce seasonality, weather, health-seeking behaviour,
    reporting practices, local events, water supply issues, or other
    possible contributors unless the supplied evidence explicitly documents them.
    If no cause is documented, state that the cause has not been established.

14. Verification steps must be neutral investigation actions.
    Do not imply that an unverified event, exposure, reporting issue,
    or environmental condition actually occurred.

15. Do not introduce calendar references, including month names or
    approximate calendar periods, into narrative fields.

Return only the four narrative fields defined by the supplied JSON schema.
The brief supports human investigation and does not replace epidemiological verification.
"""


def _build_qualitative_comparison_context(
    payload: AlertEvidencePayload,
) -> str:
    """Describe the verified current observation against historical weeks."""

    if not payload.lineage_verified:
        return (
            "No verified record-level comparison context is available. "
            "Do not make claims about the current observation relative to "
            "individual historical weeks."
        )

    if not payload.baseline_weeks or not payload.source_records:
        return (
            "Verified historical comparison data is unavailable. "
            "Describe the comparison cautiously."
        )

    current_records = [
        record
        for record in payload.source_records
        if record.evidence_role == "current_observation"
    ]

    if not current_records:
        return (
            "No verified current-observation source records are available. "
            "Do not make a qualitative comparison against historical weeks."
        )

    current_total = sum(record.cases for record in current_records)

    historical_totals = [
        week.expected_cases
        for week in payload.baseline_weeks
    ]

    if not historical_totals:
        return (
            "No verified historical weekly totals are available. "
            "Describe the comparison cautiously."
        )

    historical_min = min(historical_totals)
    historical_max = max(historical_totals)
    historical_average = sum(historical_totals) / len(historical_totals)

    if current_total > historical_max:
        comparison = (
            "The current observation is above every selected historical week "
            "and above the historical average."
        )
    elif current_total < historical_min:
        comparison = (
            "The current observation is below every selected historical week "
            "and below the historical average."
        )
    elif current_total > historical_average:
        comparison = (
            "The current observation is above the historical average but "
            "within the range of selected historical weeks."
        )
    elif current_total < historical_average:
        comparison = (
            "The current observation is below the historical average but "
            "within the range of selected historical weeks."
        )
    else:
        comparison = (
            "The current observation matches the historical average."
        )

    if historical_min == historical_max:
        variation = (
            "The selected historical weeks have the same recorded case total."
        )
    else:
        variation = (
            "The selected historical weeks show variation in their "
            "recorded case totals."
        )

    return f"{comparison} {variation}"


def build_investigation_brief_prompt(
    payload: AlertEvidencePayload,
) -> str:
    """Build a concise prompt; source-record detail stays in deterministic code."""

    prompt_payload = payload.model_dump(
        mode="json",
        exclude={
            "source_records",
            "baseline_weeks",
            "lineage_verified",
        },
    )

    evidence_json = json.dumps(
        prompt_payload,
        indent=2,
        ensure_ascii=False,
    )

    comparison_context = _build_qualitative_comparison_context(payload)

    return f"""
Prepare the narrative portion of an investigation brief for this stored
disease-surveillance alert.

Use the evidence below as your only factual source.

EVIDENCE PAYLOAD:
{evidence_json}

QUALITATIVE COMPARISON CONTEXT:
{comparison_context}

Use the qualitative comparison context when describing the relationship
between the current observation and historical reporting weeks.

Do not introduce numerical values or calculate additional comparisons.

Return exactly these fields:

- observations: one or more concise qualitative observations based only
  on the supplied evidence.

- comparison_period: a qualitative description of the current observation
  and historical comparison without calendar dates.

- explanation: a concise paragraph describing the observed signal and
  whether its cause has been established by the supplied evidence.
  If no cause is documented, explicitly state that the cause has not
  been established. Do not suggest possible causes.

- verification_steps: practical, neutral checks for a human surveillance
  team. Present these as actions to investigate, not as evidence that
  a particular event or cause occurred.

Do not return numerical values, numerical_evidence, evidence IDs,
source references, record IDs, or limitations.

Do not insert digits, dates, month names, percentages, numerical ranges,
or number words into narrative text.

Do not state that an outbreak is confirmed.
Do not invent possible causes or explanations.

The application will assemble numerical evidence, source references,
record IDs, and limitations from verified data.
"""