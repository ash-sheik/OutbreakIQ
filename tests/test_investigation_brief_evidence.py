from datetime import date
from decimal import Decimal

import pytest

from app.analytics.investigation_brief_evidence import (
    EvidenceLineageError,
    enrich_payload_with_source_lineage,
)
from app.models.investigation_brief import AlertEvidencePayload


def make_payload():
    weeks = ["2024-W31", "2024-W32", "2024-W33", "2024-W34"]
    evidence = [
        {
            "evidence_id": index,
            "record_id": None,
            "evidence_type": "historical_week",
            "evidence_description": f"Baseline week {week}: 10 cases",
        }
        for index, week in enumerate(weeks, start=1)
    ]

    evidence.append({
        "evidence_id": 5,
        "record_id": None,
        "evidence_type": "data_quality_limitation",
        "evidence_description": (
            "Records with a missing reporting date are excluded from weekly trends."
        ),
    })

    return AlertEvidencePayload(
        alert_id=42,
        rule_id="case_increase_v1",
        rule_version=1,
        disease="Dengue",
        state="Kerala",
        district="Kasaragod",
        reporting_period_start=date(2024, 8, 26),
        reporting_period_end=date(2024, 9, 1),
        observed_value=Decimal("18"),
        baseline_value=Decimal("10"),
        absolute_change=Decimal("8"),
        percentage_change=Decimal("80"),
        threshold=Decimal("50"),
        history_periods=4,
        interpretation="Analytical finding requiring verification",
        evidence=evidence,
        limitations=[evidence[-1]["evidence_description"]],
    )


def make_query_rows():
    return {
        date(2024, 8, 26): [
            {
                "record_id": 50,
                "unique_id": "CUR-50",
                "reporting_date": date(2024, 8, 27),
                "cases": 18,
                "deaths": 1,
                "source_pdf_file": "IDSP_W35_2024.pdf",
                "source_page": 12,
                "source_table_number": 2,
            }
        ],
        date(2024, 8, 19): [
            {
                "record_id": 40,
                "unique_id": "HIS-40",
                "reporting_date": date(2024, 8, 20),
                "cases": 10,
                "deaths": 0,
                "source_pdf_file": "IDSP_W34_2024.pdf",
                "source_page": 15,
                "source_table_number": 1,
            }
        ],
        date(2024, 8, 12): [
            {
                "record_id": 30,
                "unique_id": "HIS-30",
                "reporting_date": date(2024, 8, 13),
                "cases": 10,
                "deaths": 0,
                "source_pdf_file": "IDSP_W33_2024.pdf",
                "source_page": 18,
                "source_table_number": 1,
            }
        ],
        date(2024, 8, 5): [
            {
                "record_id": 20,
                "unique_id": "HIS-20",
                "reporting_date": date(2024, 8, 6),
                "cases": 10,
                "deaths": 0,
                "source_pdf_file": "IDSP_W32_2024.pdf",
                "source_page": 25,
                "source_table_number": 1,
            }
        ],
        date(2024, 7, 29): [
            {
                "record_id": 10,
                "unique_id": "HIS-10",
                "reporting_date": date(2024, 7, 30),
                "cases": 10,
                "deaths": 0,
                "source_pdf_file": "IDSP_W31_2024.pdf",
                "source_page": 19,
                "source_table_number": 1,
            }
        ],
    }


def test_enriches_payload_with_reconciled_current_and_historical_records():
    payload = make_payload()
    rows_by_start = make_query_rows()
    calls = []

    def query(disease, state, district, start, end):
        calls.append((disease, state, district, start, end))
        return rows_by_start[start]

    enriched = enrich_payload_with_source_lineage(
        payload,
        records_query=query,
    )

    assert enriched.lineage_verified is True
    assert len(enriched.source_records) == 5
    assert enriched.baseline_weeks[0].reporting_week == "2024-W31"
    assert {item.record_id for item in enriched.source_records} == {
        10, 20, 30, 40, 50
    }

    assert sum(
        item.cases
        for item in enriched.source_records
        if item.evidence_role == "current_observation"
    ) == 18

    assert len(calls) == 5
    assert payload.source_records == []  # Original immutable snapshot was not mutated.


def test_preserves_source_document_page_and_table_metadata():
    payload = make_payload()
    rows_by_start = make_query_rows()

    enriched = enrich_payload_with_source_lineage(
        payload,
        records_query=lambda *args: rows_by_start[args[3]],
    )

    current_record = next(
        item for item in enriched.source_records
        if item.record_id == 50
    )

    assert current_record.source_pdf_file == "IDSP_W35_2024.pdf"
    assert current_record.source_page == 12
    assert current_record.source_table_number == 2

    historical_record = next(
        item for item in enriched.source_records
        if item.record_id == 40
    )

    assert historical_record.source_pdf_file == "IDSP_W34_2024.pdf"
    assert historical_record.source_page == 15
    assert historical_record.source_table_number == 1


def test_allows_legacy_records_without_optional_source_metadata():
    payload = make_payload()
    rows_by_start = make_query_rows()

    for rows in rows_by_start.values():
        for row in rows:
            row.pop("source_pdf_file", None)
            row.pop("source_page", None)
            row.pop("source_table_number", None)

    enriched = enrich_payload_with_source_lineage(
        payload,
        records_query=lambda *args: rows_by_start[args[3]],
    )

    assert enriched.lineage_verified is True
    assert all(
        item.source_pdf_file is None
        and item.source_page is None
        and item.source_table_number is None
        for item in enriched.source_records
    )


def test_rejects_current_week_total_that_does_not_match_alert():
    payload = make_payload()
    rows_by_start = make_query_rows()
    rows_by_start[date(2024, 8, 26)][0]["cases"] = 17

    with pytest.raises(EvidenceLineageError, match="observed_value"):
        enrich_payload_with_source_lineage(
            payload,
            records_query=lambda *args: rows_by_start[args[3]],
        )


def test_rejects_historical_week_total_that_does_not_match_alert_evidence():
    payload = make_payload()
    rows_by_start = make_query_rows()
    rows_by_start[date(2024, 8, 19)][0]["cases"] = 11

    with pytest.raises(EvidenceLineageError, match="2024-W34"):
        enrich_payload_with_source_lineage(
            payload,
            records_query=lambda *args: rows_by_start[args[3]],
        )


def test_rejects_missing_baseline_evidence_rows():
    payload = make_payload()
    payload.history_periods = 5

    with pytest.raises(EvidenceLineageError, match="history_periods"):
        enrich_payload_with_source_lineage(
            payload,
            records_query=lambda *args: make_query_rows()[args[3]],
        )


def test_rejects_malformed_baseline_week_description():
    payload = make_payload()
    payload.evidence[0].evidence_description = "Historical week: ten cases"

    with pytest.raises(EvidenceLineageError, match="could not be parsed"):
        enrich_payload_with_source_lineage(
            payload,
            records_query=lambda *args: make_query_rows()[args[3]],
        )


def test_rejects_invalid_source_page_metadata():
    payload = make_payload()
    rows_by_start = make_query_rows()
    rows_by_start[date(2024, 8, 26)][0]["source_page"] = "not-a-page"

    with pytest.raises(EvidenceLineageError, match="source_page"):
        enrich_payload_with_source_lineage(
            payload,
            records_query=lambda *args: rows_by_start[args[3]],
        )


def test_rejects_fractional_source_page_metadata():
    payload = make_payload()
    rows_by_start = make_query_rows()
    rows_by_start[date(2024, 8, 26)][0]["source_page"] = 12.5

    with pytest.raises(EvidenceLineageError, match="source_page"):
        enrich_payload_with_source_lineage(
            payload,
            records_query=lambda *args: rows_by_start[args[3]],
        )


def test_rejects_fractional_source_table_number_metadata():
    payload = make_payload()
    rows_by_start = make_query_rows()
    rows_by_start[date(2024, 8, 26)][0]["source_table_number"] = 2.5

    with pytest.raises(EvidenceLineageError, match="source_table_number"):
        enrich_payload_with_source_lineage(
            payload,
            records_query=lambda *args: rows_by_start[args[3]],
        )
