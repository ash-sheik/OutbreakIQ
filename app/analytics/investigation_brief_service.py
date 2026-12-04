
"""Orchestration service for v5 evidence-grounded investigation briefs."""

import json

from app.analytics.investigation_brief_generator import (
    generate_investigation_brief as generate_with_groq,
)
from app.analytics.investigation_brief_prompt import PROMPT_VERSION
from app.analytics.investigation_brief_evidence import (
    EvidenceLineageError,
    enrich_payload_with_source_lineage,
)
from app.analytics.investigation_brief_assembler import assemble_investigation_brief
from app.analytics.investigation_brief_validator import validate_investigation_brief
from app.groq_client import GROQ_MODEL
from app.models.investigation_brief import (
    AlertEvidencePayload,
    InvestigationBriefRecord,
    InvestigationBriefResponse,
)
from app.repositories.anomaly_alert_repository import get_alert_by_id
from app.repositories.investigation_brief_repository import (
    BriefStateConflictError,
    create_pending_brief,
    get_brief_by_alert,
    get_brief_by_id,
    mark_brief_attempt,
    mark_brief_failed,
    mark_brief_generated,
)



class InvestigationBriefServiceError(Exception):
    """Raised when the investigation brief workflow fails."""

    def __init__(
        self,
        message: str,
        category: str | None = None,
    ):
        super().__init__(message)

        if category is not None:
            self.category = category
        else:
            self.category = self._infer_category(message)

    @staticmethod
    def _infer_category(message: str) -> str:
        """Infer the appropriate error category from its message."""

        normalized = message.lower()

        # Not found
        if "not found" in normalized:
            return "not_found"

        # Conflict
        conflict_keywords = (
            "already pending",
            "cannot be claimed",
            "could not be claimed",
            "state changed",
            "only failed investigation briefs",
            "cannot be retried",
        )

        if any(keyword in normalized for keyword in conflict_keywords):
            return "conflict"

        # Invalid evidence
        evidence_keywords = (
            "evidence could not be verified",
            "does not contain verified",
            "does not contain a verified",
            "valid percentage change",
        )

        if any(keyword in normalized for keyword in evidence_keywords):
            return "invalid_evidence"

        # Default for generation failures
        return "generation_failed"


def _build_evidence_payload(alert: dict) -> AlertEvidencePayload:
    """Build a validated payload from an existing anomaly alert."""

    evidence_items = alert.get("evidence", [])
    evidence = [
        {
            "evidence_id": item["evidence_id"],
            "record_id": item.get("record_id"),
            "evidence_type": item["evidence_type"],
            "evidence_description": item["evidence_description"],
            "created_at": item.get("created_at"),
        }
        for item in evidence_items
    ]

    limitations = [
        item["evidence_description"]
        for item in evidence_items
        if item["evidence_type"] == "data_quality_limitation"
    ]

    return AlertEvidencePayload(
        alert_id=alert["alert_id"],
        rule_id=alert["rule_id"],
        rule_version=alert["rule_version"],
        disease=alert["disease"],
        state=alert["state"],
        district=alert["district"],
        reporting_period_start=alert["reporting_period_start"],
        reporting_period_end=alert["reporting_period_end"],
        observed_value=alert["observed_value"],
        baseline_value=alert["baseline_value"],
        absolute_change=alert["absolute_change"],
        percentage_change=alert.get("percentage_change"),
        threshold=alert["threshold"],
        history_periods=alert["history_periods"],
        interpretation=alert["interpretation"],
        evidence=evidence,
        limitations=limitations,
    )


def _has_usable_evidence(payload: AlertEvidencePayload) -> bool:
    """Check that the v5 brief has reconciled source records and baseline context."""

    has_baseline_evidence = any(
        item.evidence_type == "historical_week"
        and item.evidence_description.strip()
        for item in payload.evidence
    )

    return bool(
        has_baseline_evidence
        and payload.lineage_verified
        and payload.baseline_weeks
        and payload.source_records
        and payload.percentage_change is not None
    )


def _decode_json_field(value):
    if isinstance(value, str):
        return json.loads(value)
    return value


def _build_brief_record(record: dict) -> InvestigationBriefRecord:
    normalized = dict(record)
    normalized["evidence_payload"] = _decode_json_field(
        normalized["evidence_payload"]
    )

    if normalized.get("brief_response") is not None:
        normalized["brief_response"] = _decode_json_field(
            normalized["brief_response"]
        )

    return InvestigationBriefRecord.model_validate(normalized)


def generate_brief_for_alert(
    alert_id: int,
    retry_failed: bool = False,
) -> InvestigationBriefRecord:
    """Generate a v5 brief; retries reuse the original verified evidence snapshot."""

    record = get_brief_by_alert(
        alert_id=alert_id,
        model_name=GROQ_MODEL,
        prompt_version=PROMPT_VERSION,
    )

    if record is None:
        if retry_failed:
            raise InvestigationBriefServiceError(
                "No existing failed investigation brief was found for this alert and model."
            )

        alert = get_alert_by_id(alert_id)
        if alert is None:
            raise InvestigationBriefServiceError(
                f"Anomaly alert {alert_id} was not found."
            )

        payload = _build_evidence_payload(alert)

        try:
            payload = enrich_payload_with_source_lineage(payload)
        except EvidenceLineageError as exc:
            raise InvestigationBriefServiceError(
                f"Source evidence could not be verified for this alert: {exc}"
            ) from exc

        if not _has_usable_evidence(payload):
            raise InvestigationBriefServiceError(
                "This alert does not contain verified historical and current source records with a valid percentage change."
            )

        brief_id = create_pending_brief(
            alert_id=alert_id,
            model_name=GROQ_MODEL,
            prompt_version=PROMPT_VERSION,
            evidence_payload=payload.model_dump(mode="json"),
        )

        record = get_brief_by_id(brief_id)
        if record is None:
            raise InvestigationBriefServiceError(
                "The investigation brief record could not be retrieved."
            )

    brief_id = record["brief_id"]
    status = record["status"]

    # Enforce retry rules before returning any existing record.
    if retry_failed and status != "failed":
        raise InvestigationBriefServiceError(
            "Only failed investigation briefs can be retried."
        )

    if status == "generated":
        return _build_brief_record(record)

    if status == "failed" and not retry_failed:
        raise InvestigationBriefServiceError(
            "This brief previously failed. Set retry_failed=True to retry generation."
        )

    if status == "pending" and record["attempt_count"] > 0:
        raise InvestigationBriefServiceError(
            "An investigation brief generation attempt is already pending."
        )

    if status not in ("pending", "failed"):
        raise InvestigationBriefServiceError(
            f"Unsupported investigation brief status: {status}."
        )

    payload = AlertEvidencePayload.model_validate(
        _decode_json_field(record["evidence_payload"])
    )

    if not _has_usable_evidence(payload):
        raise InvestigationBriefServiceError(
            "The stored v5 brief does not contain a verified source-record snapshot with a valid percentage change."
        )

    try:
        attempt_claimed = mark_brief_attempt(
            brief_id,
            retry_failed=retry_failed,
        )

        if not attempt_claimed:
            raise BriefStateConflictError(
                "The investigation brief attempt could not be claimed."
            )

    except BriefStateConflictError as exc:
        raise InvestigationBriefServiceError(
            "Investigation brief is already pending or its state changed."
        ) from exc

    try:
        narrative = generate_with_groq(payload)

        assembled_response = assemble_investigation_brief(
            narrative,
            payload,
        )

        validated_response: InvestigationBriefResponse = (
            validate_investigation_brief(
                assembled_response,
                payload,
            )
        )

        mark_brief_generated(
            brief_id,
            validated_response.model_dump(mode="json"),
        )

    except Exception as exc:
        try:
            mark_brief_failed(
                brief_id,
                f"{type(exc).__name__}: {exc}",
            )
        except Exception as persistence_error:
            raise InvestigationBriefServiceError(
                "Brief generation failed and its failure status could not be persisted."
            ) from persistence_error

        raise InvestigationBriefServiceError(
            f"Investigation brief generation failed: {exc}"
        ) from exc

    final_record = get_brief_by_id(brief_id)

    if final_record is None:
        raise InvestigationBriefServiceError(
            "Generated brief could not be retrieved after saving."
        )

    return _build_brief_record(final_record)
