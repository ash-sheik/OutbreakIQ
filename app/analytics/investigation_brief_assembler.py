"""Deterministic assembly of all facts and references in a v3 brief."""

from app.models.investigation_brief import (
    AlertEvidencePayload,
    BriefSourceReference,
    InvestigationBriefNarrative,
    InvestigationBriefResponse,
    NumericalClaim,
)


def build_numerical_evidence(
    payload: AlertEvidencePayload,
) -> list[NumericalClaim]:
    """Create numerical claims from the verified alert and source snapshot."""

    current_ids = sorted(
        item.record_id
        for item in payload.source_records
        if item.evidence_role == "current_observation"
    )

    baseline_ids = sorted(
        item.record_id
        for item in payload.source_records
        if item.evidence_role == "historical_baseline"
    )

    all_comparison_ids = sorted(set(current_ids + baseline_ids))

    baseline_evidence_ids = sorted(
        item.evidence_id
        for item in payload.baseline_weeks
    )

    claims = [
        NumericalClaim(
            metric="Observed cases",
            value=payload.observed_value,
            unit="cases",
            fact_reference="alert.observed_value",
            record_ids=current_ids,
        ),
        NumericalClaim(
            metric="Historical baseline cases per reporting week",
            value=payload.baseline_value,
            unit="cases per week",
            fact_reference="alert.baseline_value",
            evidence_ids=baseline_evidence_ids,
            record_ids=baseline_ids,
        ),
        NumericalClaim(
            metric="Change from historical baseline",
            value=payload.absolute_change,
            unit="cases",
            fact_reference="alert.absolute_change",
            evidence_ids=baseline_evidence_ids,
            record_ids=all_comparison_ids,
        ),
        NumericalClaim(
            metric="Percentage change from historical baseline",
            value=payload.percentage_change,
            unit="%",
            fact_reference="alert.percentage_change",
            evidence_ids=baseline_evidence_ids,
            record_ids=all_comparison_ids,
        ),
        NumericalClaim(
            metric="Configured alert threshold",
            value=payload.threshold,
            unit="%",
            fact_reference="alert.threshold",
        ),
        NumericalClaim(
            metric="Historical reporting periods used",
            value=payload.history_periods,
            unit="weeks",
            fact_reference="alert.history_periods",
            evidence_ids=baseline_evidence_ids,
        ),
    ]

    return claims


def build_source_references(
    payload: AlertEvidencePayload,
) -> list[BriefSourceReference]:
    """Create exact references to anomaly evidence and linked source records."""

    # Group historical source record IDs by their reporting week.
    records_by_week: dict[str, list[int]] = {}

    for record in payload.source_records:
        if record.evidence_role == "historical_baseline":
            records_by_week.setdefault(
                record.reporting_week,
                [],
            ).append(record.record_id)

    # Map each baseline evidence ID to its reporting week.
    week_by_evidence_id = {
        week.evidence_id: week.reporting_week
        for week in payload.baseline_weeks
    }

    references: list[BriefSourceReference] = []

    for item in payload.evidence:

        # Data-quality limitations are handled separately.
        if item.evidence_type == "data_quality_limitation":
            continue

        record_ids: list[int] = []

        reporting_week = week_by_evidence_id.get(
            item.evidence_id
        )

        if reporting_week is not None:
            # Link the evidence to its historical outbreak records.
            record_ids = sorted(
                set(
                    records_by_week.get(
                        reporting_week,
                        [],
                    )
                )
            )

        elif item.record_id is not None:
            # Preserve direct record-level references when available.
            record_ids = [item.record_id]

        references.append(
            BriefSourceReference(
                evidence_id=item.evidence_id,
                record_id=item.record_id,
                description=item.evidence_description,
                record_ids=record_ids,
            )
        )

    return references


def assemble_investigation_brief(
    narrative: InvestigationBriefNarrative,
    payload: AlertEvidencePayload,
) -> InvestigationBriefResponse:
    """Combine generated prose with deterministic numbers, IDs and limitations."""

    return InvestigationBriefResponse(
        observations=narrative.observations,
        comparison_period=narrative.comparison_period,
        numerical_evidence=build_numerical_evidence(payload),
        explanation=narrative.explanation,
        verification_steps=narrative.verification_steps,
        source_references=build_source_references(payload),
        limitations=list(payload.limitations),
        source_record_references=list(payload.source_records),
    )