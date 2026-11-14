
from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from app.analytics.investigation_brief_generator import (
    InvestigationBriefGenerationError,
    _build_strict_json_schema,
    generate_investigation_brief,
)
from app.groq_client import GROQ_MODEL
from app.models.investigation_brief import (
    AlertEvidencePayload,
    InvestigationBriefNarrative,
)


@pytest.fixture
def evidence_payload():
    return AlertEvidencePayload(
        alert_id=101,
        rule_id="case_increase_v1",
        rule_version=1,
        disease="Acute Diarrheal Disease",
        state="Odisha",
        district="Balangir",
        reporting_period_start=date(2024, 7, 15),
        reporting_period_end=date(2024, 7, 21),
        observed_value=Decimal("100"),
        baseline_value=Decimal("50"),
        absolute_change=Decimal("50"),
        percentage_change=Decimal("100"),
        threshold=Decimal("50"),
        history_periods=4,
        interpretation="Observed cases exceeded the threshold.",
        evidence=[
            {
                "evidence_id": 10,
                "record_id": None,
                "evidence_type": "historical_week",
                "evidence_description": "Baseline week 2024-W27: 50 cases",
            }
        ],
    )


def valid_narrative_json():
    return (
        '{"observations":["The latest reporting period shows an elevated signal."],'
        '"comparison_period":"The current reporting week compared with prior available reporting weeks.",'
        '"explanation":"The signal warrants verification and does not establish an outbreak or its cause.",'
        '"verification_steps":["Confirm submitted figures with the district surveillance team."]}'
    )


def mock_client(content, finish_reason="stop", refusal=None):
    client = MagicMock()

    message = MagicMock(
        content=content,
        refusal=refusal,
    )

    choice = MagicMock(
        message=message,
        finish_reason=finish_reason,
    )

    client.chat.completions.create.return_value = MagicMock(
        choices=[choice]
    )

    return client


def test_generate_valid_narrative(evidence_payload):
    client = mock_client(valid_narrative_json())

    result = generate_investigation_brief(
        evidence_payload,
        client=client,
    )

    assert isinstance(result, InvestigationBriefNarrative)
    assert result.observations

    client.chat.completions.create.assert_called_once()
    client.close.assert_not_called()


def test_rejects_invalid_narrative_schema(evidence_payload):
    client = mock_client('{"unexpected_field":"invalid"}')

    with pytest.raises(
        InvestigationBriefGenerationError,
        match="narrative schema",
    ):
        generate_investigation_brief(
            evidence_payload,
            client=client,
        )

    client.close.assert_not_called()


def test_rejects_invalid_json(evidence_payload):
    client = mock_client("{invalid json")

    with pytest.raises(
        InvestigationBriefGenerationError,
        match="narrative schema",
    ):
        generate_investigation_brief(
            evidence_payload,
            client=client,
        )


def test_rejects_empty_response(evidence_payload):
    client = mock_client("")

    with pytest.raises(
        InvestigationBriefGenerationError,
        match="empty response",
    ):
        generate_investigation_brief(
            evidence_payload,
            client=client,
        )


def test_rejects_whitespace_response(evidence_payload):
    client = mock_client("   ")

    with pytest.raises(
        InvestigationBriefGenerationError,
        match="empty response",
    ):
        generate_investigation_brief(
            evidence_payload,
            client=client,
        )


def test_rejects_truncated_response(evidence_payload):
    client = mock_client(
        "{}",
        finish_reason="length",
    )

    with pytest.raises(
        InvestigationBriefGenerationError,
        match="truncated",
    ):
        generate_investigation_brief(
            evidence_payload,
            client=client,
        )


def test_rejects_refusal_response(evidence_payload):
    client = mock_client(
        "",
        refusal="I cannot generate this response.",
    )

    with pytest.raises(
        InvestigationBriefGenerationError,
        match="refused",
    ):
        generate_investigation_brief(
            evidence_payload,
            client=client,
        )


def test_rejects_response_without_choices(evidence_payload):
    client = MagicMock()

    client.chat.completions.create.return_value = MagicMock(
        choices=[]
    )

    with pytest.raises(
        InvestigationBriefGenerationError,
        match="no response choices",
    ):
        generate_investigation_brief(
            evidence_payload,
            client=client,
        )

    client.close.assert_not_called()


def test_uses_narrative_only_schema_and_configured_model(evidence_payload):
    client = mock_client(valid_narrative_json())

    generate_investigation_brief(
        evidence_payload,
        client=client,
    )

    kwargs = client.chat.completions.create.call_args.kwargs

    assert kwargs["model"] == GROQ_MODEL

    schema = kwargs["response_format"]["json_schema"]["schema"]

    assert schema == _build_strict_json_schema(
        InvestigationBriefNarrative.model_json_schema()
    )

    assert "numerical_evidence" not in schema["properties"]
    assert "source_references" not in schema["properties"]
    assert "source_record_references" not in schema["properties"]
    assert "limitations" not in schema["properties"]

    assert kwargs["response_format"]["json_schema"]["strict"] is True


def test_uses_expected_system_and_user_messages(evidence_payload):
    client = mock_client(valid_narrative_json())

    generate_investigation_brief(
        evidence_payload,
        client=client,
    )

    kwargs = client.chat.completions.create.call_args.kwargs
    messages = kwargs["messages"]

    assert len(messages) == 2
    assert messages[0]["role"] == "system"
    assert messages[1]["role"] == "user"

    assert "public health disease surveillance" in messages[0]["content"]
    assert "Acute Diarrheal Disease" in messages[1]["content"]


def test_uses_configured_generation_parameters(evidence_payload):
    client = mock_client(valid_narrative_json())

    generate_investigation_brief(
        evidence_payload,
        client=client,
    )

    kwargs = client.chat.completions.create.call_args.kwargs

    assert kwargs["max_completion_tokens"] == 1400
    assert kwargs["reasoning_effort"] == "low"


def test_wraps_provider_exception(evidence_payload):
    client = MagicMock()

    client.chat.completions.create.side_effect = RuntimeError(
        "Provider connection failed"
    )

    with pytest.raises(
        InvestigationBriefGenerationError,
        match="Groq generation failed",
    ):
        generate_investigation_brief(
            evidence_payload,
            client=client,
        )

    client.close.assert_not_called()


def test_internally_created_client_is_closed():
    client = mock_client(valid_narrative_json())

    with patch(
        "app.analytics.investigation_brief_generator.get_groq_client",
        return_value=client,
    ) as get_client:
        result = generate_investigation_brief(
            # The payload is supplied by the fixture in the separate test.
            evidence_payload=make_test_payload(),
        )

    assert isinstance(result, InvestigationBriefNarrative)
    get_client.assert_called_once()
    client.close.assert_called_once()


def test_internally_created_client_is_closed_after_generation_failure():
    client = mock_client(
        "",
    )

    with patch(
        "app.analytics.investigation_brief_generator.get_groq_client",
        return_value=client,
    ):
        with pytest.raises(
            InvestigationBriefGenerationError,
            match="empty response",
        ):
            generate_investigation_brief(
                evidence_payload=make_test_payload(),
            )

    client.close.assert_called_once()


def test_client_initialization_failure_is_wrapped(evidence_payload):
    with patch(
        "app.analytics.investigation_brief_generator.get_groq_client",
        side_effect=RuntimeError("Client initialization failed"),
    ):
        with pytest.raises(
            InvestigationBriefGenerationError,
            match="Groq generation failed",
        ):
            generate_investigation_brief(evidence_payload)


def test_strict_schema_builder_does_not_mutate_original_schema():
    original_schema = {
        "title": "Example",
        "type": "object",
        "properties": {
            "name": {
                "title": "Name",
                "type": "string",
                "default": "unknown",
            },
            "items": {
                "type": "array",
                "minItems": 1,
                "items": {
                    "title": "Item",
                    "type": "object",
                    "properties": {
                        "value": {
                            "type": "string",
                        }
                    },
                },
            },
        },
    }

    import copy

    original_copy = copy.deepcopy(original_schema)

    result = _build_strict_json_schema(original_schema)

    assert original_schema == original_copy
    assert "title" not in result
    assert result["required"] == ["name", "items"]
    assert result["additionalProperties"] is False
    assert "default" not in result["properties"]["name"]
    assert "minItems" not in result["properties"]["items"]

    nested_schema = result["properties"]["items"]["items"]

    assert nested_schema["required"] == ["value"]
    assert nested_schema["additionalProperties"] is False


def make_test_payload():
    return AlertEvidencePayload(
        alert_id=101,
        rule_id="case_increase_v1",
        rule_version=1,
        disease="Acute Diarrheal Disease",
        state="Odisha",
        district="Balangir",
        reporting_period_start=date(2024, 7, 15),
        reporting_period_end=date(2024, 7, 21),
        observed_value=Decimal("100"),
        baseline_value=Decimal("50"),
        absolute_change=Decimal("50"),
        percentage_change=Decimal("100"),
        threshold=Decimal("50"),
        history_periods=4,
        interpretation="Observed cases exceeded the threshold.",
        evidence=[
            {
                "evidence_id": 10,
                "record_id": None,
                "evidence_type": "historical_week",
                "evidence_description": "Baseline week 2024-W27: 50 cases",
            }
        ],
    )
