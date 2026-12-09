
import pytest
from unittest.mock import patch
from mysql.connector import IntegrityError

from app.ingestion.pipeline import ingest_csv_bytes


CSV_HEADER = (
    "unique_id,state,district,disease,cases,deaths,"
    "outbreak_start_date,reporting_date,status\n"
)

VALID_ROW = (
    "KL/KSD/2024/101,Kerala,Kasaragod,Dengue,"
    "25,2,2024-01-01,2024-01-10,Active\n"
)

INVALID_ROW = (
    "KL/KSD/2024/102,Kerala,Kasaragod,Dengue,"
    "5,10,2024-01-01,2024-01-10,Active\n"
)


@pytest.fixture
def mocked_pipeline():
    with (
        patch("app.ingestion.pipeline.get_or_create_source_document",
              return_value=10) as source,
        patch("app.ingestion.pipeline.create_ingestion_run",
              return_value=20) as create_run,
        patch("app.ingestion.pipeline.save_rejected_records") as rejected,
        patch("app.ingestion.pipeline.save_data_quality_issues") as quality,
        patch("app.ingestion.pipeline.save_outbreaks_with_lineage") as save,
        patch("app.ingestion.pipeline.complete_ingestion_run") as complete,
        patch("app.ingestion.pipeline.update_source_document_status") as update,
    ):
        yield {
            "source": source,
            "create_run": create_run,
            "rejected": rejected,
            "quality": quality,
            "save": save,
            "complete": complete,
            "update": update,
        }


def test_ingest_csv_bytes_success(mocked_pipeline):
    mocked_pipeline["save"].side_effect = lambda outbreaks, **kwargs: [
        (outbreak, None) for outbreak in outbreaks
    ]

    result = ingest_csv_bytes(
        content=(CSV_HEADER + VALID_ROW).encode("utf-8"),
        filename="sample.csv",
    )

    assert result["status"] == "completed"
    assert result["total_records"] == 1
    assert result["imported"] == 1
    assert result["duplicates"] == 0
    assert result["invalid"] == 0
    assert result["failed"] == 0

    mocked_pipeline["source"].assert_called_once()
    mocked_pipeline["create_run"].assert_called_once_with(10)
    mocked_pipeline["save"].assert_called_once()
    mocked_pipeline["complete"].assert_called_once()
    mocked_pipeline["update"].assert_called_once_with(10, "completed")


def test_ingest_csv_bytes_rejects_invalid_records(mocked_pipeline):
    mocked_pipeline["save"].return_value = []

    result = ingest_csv_bytes(
        content=(CSV_HEADER + INVALID_ROW).encode("utf-8"),
        filename="invalid.csv",
    )

    assert result["status"] == "completed"
    assert result["total_records"] == 1
    assert result["imported"] == 0
    assert result["invalid"] == 1
    assert result["failed"] == 0
    assert len(result["validation_errors"]) == 1

    mocked_pipeline["rejected"].assert_called_once()
    mocked_pipeline["save"].assert_called_once_with(
        [],
        source_id=10,
        ingestion_run_id=20,
    )


def test_ingest_csv_bytes_classifies_duplicates(mocked_pipeline):
    duplicate_error = IntegrityError(
        msg="Duplicate entry",
        errno=1062,
    )

    mocked_pipeline["save"].side_effect = lambda outbreaks, **kwargs: [
        (outbreak, duplicate_error) for outbreak in outbreaks
    ]

    result = ingest_csv_bytes(
        content=(CSV_HEADER + VALID_ROW).encode("utf-8"),
        filename="duplicate.csv",
    )

    assert result["status"] == "completed"
    assert result["imported"] == 0
    assert result["duplicates"] == 1
    assert result["failed"] == 0
    assert result["invalid"] == 0


def test_ingest_csv_bytes_tracks_record_level_failures(mocked_pipeline):
    database_error = RuntimeError("Simulated database failure")

    mocked_pipeline["save"].side_effect = lambda outbreaks, **kwargs: [
        (outbreaks[0], database_error)
    ]

    result = ingest_csv_bytes(
        content=(CSV_HEADER + VALID_ROW).encode("utf-8"),
        filename="failed.csv",
    )

    assert result["status"] == "completed_with_errors"
    assert result["imported"] == 0
    assert result["duplicates"] == 0
    assert result["failed"] == 1
    assert result["invalid"] == 0

    assert result["import_errors"][0]["unique_id"] == "KL/KSD/2024/101"
    assert "Simulated database failure" in result["import_errors"][0]["error"]

    mocked_pipeline["update"].assert_called_once_with(
        10,
        "completed_with_errors",
    )



def test_ingestion_preserves_accurate_counts_when_source_update_fails(
    mocked_pipeline,
):
    mocked_pipeline["save"].side_effect = lambda outbreaks, **kwargs: [
        (outbreak, None) for outbreak in outbreaks
    ]

    mocked_pipeline["update"].side_effect = RuntimeError(
        "Source status update failed"
    )

    with pytest.raises(
        RuntimeError,
        match="Source status update failed",
    ):
        ingest_csv_bytes(
            content=(CSV_HEADER + VALID_ROW).encode("utf-8"),
            filename="partial_failure.csv",
        )

    # Successful database inserts must retain their original audit counts.
    assert mocked_pipeline["complete"].call_count == 1

    completion = mocked_pipeline["complete"].call_args
    assert completion.kwargs["status"] == "completed"
    assert completion.kwargs["processed"] == 1
    assert completion.kwargs["accepted"] == 1
    assert completion.kwargs["failed"] == 0

    mocked_pipeline["update"].assert_called_once()


def test_failure_recording_preserves_original_error(mocked_pipeline):
    mocked_pipeline["quality"].side_effect = RuntimeError(
        "Original quality persistence failure"
    )
    mocked_pipeline["complete"].side_effect = RuntimeError(
        "Failure while recording ingestion status"
    )

    with pytest.raises(
        RuntimeError,
        match="Original quality persistence failure",
    ):
        ingest_csv_bytes(
            content=(CSV_HEADER + VALID_ROW).encode("utf-8"),
            filename="audit_failure.csv",
        )

    mocked_pipeline["quality"].assert_called_once()
    mocked_pipeline["complete"].assert_called_once()


def test_ingestion_rejects_rows_with_extra_csv_values(mocked_pipeline):
    malformed_row = (
        "KL/KSD/2024/101,Kerala,Kasaragod,Dengue,"
        "25,2,2024-01-01,2024-01-10,Active,UNEXPECTED_VALUE\n"
    )

    mocked_pipeline["save"].return_value = []

    result = ingest_csv_bytes(
        content=(CSV_HEADER + malformed_row).encode("utf-8"),
        filename="extra_column.csv",
    )

    assert result["imported"] == 0
    assert result["invalid"] == 1
    assert result["failed"] == 0
    assert len(result["validation_errors"]) == 1


def test_source_registration_failure_stops_ingestion(mocked_pipeline):
    mocked_pipeline["source"].side_effect = RuntimeError(
        "Source registration failed"
    )

    with pytest.raises(
        RuntimeError,
        match="Source registration failed",
    ):
        ingest_csv_bytes(
            content=(CSV_HEADER + VALID_ROW).encode("utf-8"),
            filename="source_failure.csv",
        )

    mocked_pipeline["source"].assert_called_once()
    mocked_pipeline["create_run"].assert_not_called()
    mocked_pipeline["rejected"].assert_not_called()
    mocked_pipeline["quality"].assert_not_called()
    mocked_pipeline["save"].assert_not_called()
    mocked_pipeline["complete"].assert_not_called()
    mocked_pipeline["update"].assert_not_called()


def test_ingestion_run_creation_failure_stops_processing(mocked_pipeline):
    mocked_pipeline["create_run"].side_effect = RuntimeError(
        "Ingestion run creation failed"
    )

    with pytest.raises(
        RuntimeError,
        match="Ingestion run creation failed",
    ):
        ingest_csv_bytes(
            content=(CSV_HEADER + VALID_ROW).encode("utf-8"),
            filename="run_creation_failure.csv",
        )

    mocked_pipeline["source"].assert_called_once()
    mocked_pipeline["create_run"].assert_called_once_with(10)

    mocked_pipeline["rejected"].assert_not_called()
    mocked_pipeline["quality"].assert_not_called()
    mocked_pipeline["save"].assert_not_called()
    mocked_pipeline["complete"].assert_not_called()
    mocked_pipeline["update"].assert_not_called()

def test_rejected_record_persistence_failure_marks_run_failed(
    mocked_pipeline,
):
    mocked_pipeline["rejected"].side_effect = RuntimeError(
        "Rejected record persistence failed"
    )

    with pytest.raises(
        RuntimeError,
        match="Rejected record persistence failed",
    ):
        ingest_csv_bytes(
            content=(CSV_HEADER + INVALID_ROW).encode("utf-8"),
            filename="rejected_persistence_failure.csv",
        )

    mocked_pipeline["rejected"].assert_called_once()

    # Later persistence operations must not run.
    mocked_pipeline["quality"].assert_not_called()
    mocked_pipeline["save"].assert_not_called()

    # The run should be marked failed with the known record counts.
    mocked_pipeline["complete"].assert_called_once()

    completion = mocked_pipeline["complete"].call_args
    assert completion.kwargs["status"] == "failed"
    assert completion.kwargs["processed"] == 1
    assert completion.kwargs["accepted"] == 0
    assert completion.kwargs["rejected"] == 1
    assert completion.kwargs["failed"] == 1

    mocked_pipeline["update"].assert_called_once_with(10, "failed")

def test_quality_issue_persistence_failure_marks_run_failed(
    mocked_pipeline,
):
    mocked_pipeline["quality"].side_effect = RuntimeError(
        "Quality issue persistence failed"
    )

    with pytest.raises(
        RuntimeError,
        match="Quality issue persistence failed",
    ):
        ingest_csv_bytes(
            content=(CSV_HEADER + VALID_ROW).encode("utf-8"),
            filename="quality_persistence_failure.csv",
        )

    mocked_pipeline["quality"].assert_called_once()
    mocked_pipeline["save"].assert_not_called()

    mocked_pipeline["complete"].assert_called_once()

    completion = mocked_pipeline["complete"].call_args
    assert completion.kwargs["status"] == "failed"
    assert completion.kwargs["processed"] == 1
    assert completion.kwargs["accepted"] == 0
    assert completion.kwargs["failed"] == 1

    mocked_pipeline["update"].assert_called_once_with(10, "failed")

def test_ingestion_handles_mixed_valid_invalid_and_duplicate_records(
    mocked_pipeline,
):
    second_valid_row = (
        "KL/KSD/2024/103,Kerala,Kasaragod,Malaria,"
        "15,1,2024-02-01,2024-02-10,Active\n"
    )

    duplicate_error = IntegrityError(
        msg="Duplicate entry",
        errno=1062,
    )

    def mock_save(outbreaks, **kwargs):
        return [
            (outbreaks[0], None),
            (outbreaks[1], duplicate_error),
        ]

    mocked_pipeline["save"].side_effect = mock_save

    content = (
        CSV_HEADER
        + VALID_ROW
        + INVALID_ROW
        + second_valid_row
    ).encode("utf-8")

    result = ingest_csv_bytes(
        content=content,
        filename="mixed_records.csv",
    )

    assert result["total_records"] == 3
    assert result["imported"] == 1
    assert result["invalid"] == 1
    assert result["duplicates"] == 1
    assert result["failed"] == 0
    assert result["status"] == "completed"

    completion = mocked_pipeline["complete"].call_args
    assert completion.kwargs["processed"] == 3
    assert completion.kwargs["accepted"] == 1
    assert completion.kwargs["rejected"] == 1
    assert completion.kwargs["duplicates"] == 1
    assert completion.kwargs["failed"] == 0
