
"""Groq narrative-generation service for Module 06 investigation briefs."""

import copy
import logging

from pydantic import ValidationError

from app.groq_client import get_groq_client, GROQ_MODEL
from app.models.investigation_brief import (
    AlertEvidencePayload,
    InvestigationBriefNarrative,
)
from app.analytics.investigation_brief_prompt import (
    SYSTEM_INSTRUCTION,
    build_investigation_brief_prompt,
)


logger = logging.getLogger(__name__)


class InvestigationBriefGenerationError(Exception):
    """Raised when a narrative cannot be generated."""


def _build_strict_json_schema(schema: dict) -> dict:
    """Prepare a Pydantic JSON schema for Groq strict mode."""

    result = copy.deepcopy(schema)

    def prepare(node):
        if isinstance(node, dict):
            node.pop("default", None)
            node.pop("title", None)
            node.pop("minItems", None)

            if node.get("type") == "object":
                properties = node.get("properties", {})
                node["required"] = list(properties.keys())
                node["additionalProperties"] = False

            for value in list(node.values()):
                prepare(value)

        elif isinstance(node, list):
            for item in node:
                prepare(item)

    prepare(result)
    return result


def generate_investigation_brief(
    evidence_payload: AlertEvidencePayload,
    client=None,
) -> InvestigationBriefNarrative:
    """Generate narrative prose only; no numeric facts or references are model-authored."""

    owns_client = client is None

    try:
        if owns_client:
            client = get_groq_client()

        prompt = build_investigation_brief_prompt(evidence_payload)

        response_schema = _build_strict_json_schema(
            InvestigationBriefNarrative.model_json_schema()
        )

        response = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": SYSTEM_INSTRUCTION,
                },
                {
                    "role": "user",
                    "content": prompt,
                },
            ],
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "investigation_brief_narrative",
                    "strict": True,
                    "schema": response_schema,
                },
            },
            max_completion_tokens=1400,
            reasoning_effort="low",
        )

        if not response.choices:
            raise InvestigationBriefGenerationError(
                "Groq returned no response choices."
            )

        choice = response.choices[0]
        message = choice.message

        if choice.finish_reason == "length":
            raise InvestigationBriefGenerationError(
                "Groq response was truncated because the completion token limit was reached."
            )

        refusal = getattr(message, "refusal", None)

        if isinstance(refusal, str) and refusal.strip():
            raise InvestigationBriefGenerationError(
                "Groq refused to generate the narrative."
            )

        response_text = message.content

        if not isinstance(response_text, str) or not response_text.strip():
            raise InvestigationBriefGenerationError(
                "Groq returned an empty response."
            )

        return InvestigationBriefNarrative.model_validate_json(response_text)

    except ValidationError as exc:
        raise InvestigationBriefGenerationError(
            "Groq returned a response that does not match the narrative schema."
        ) from exc

    except InvestigationBriefGenerationError:
        raise

    except Exception as exc:
        details = str(exc)

        error_response = getattr(exc, "response", None)
        response_text = getattr(error_response, "text", None)

        if isinstance(response_text, str) and response_text.strip():
            details += f"; response_body={response_text[:2000]}"
        else:
            error_body = getattr(exc, "body", None)

            if error_body is not None:
                details += f"; error_body={error_body!r}"

        raise InvestigationBriefGenerationError(
            f"Groq generation failed: {details}"
        ) from exc

    finally:
        if owns_client and client is not None:
            try:
                client.close()
            except Exception:
                logger.exception(
                    "Failed to close the internally created Groq client."
                )
