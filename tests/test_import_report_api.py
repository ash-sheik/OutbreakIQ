
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_legacy_import_returns_success_when_report_cannot_be_saved(
    tmp_path,
):
    mock_results = {
        "imported": 3,
        "duplicates": 0,
        "invalid": 0,
        "failed": 0,
        "errors": [],
    }

    with (
        patch(
            "app.main.import_outbreaks_from_csv",
            return_value=mock_results,
        ),
        patch(
            "app.ingestion.import_report.IMPORT_REPORT_PATH",
            tmp_path,
        ),
    ):
        response = client.post("/outbreaks/import-csv")

    assert response.status_code == 200

    data = response.json()

    assert data["summary"]["imported"] == 3
    assert data["import_report"]["report_persistence"]["status"] == "failed"
    assert data["import_report"]["report_persistence"]["warning"]


def test_upload_import_returns_success_when_report_cannot_be_saved(
    tmp_path,
):
    csv_path = (
        Path(__file__).resolve().parents[1]
        / "data"
        / "sample_outbreaks.csv"
    )

    mock_results = {
        "imported": 3,
        "duplicates": 0,
        "failed": 0,
        "errors": [],
    }

    with (
        patch(
            "app.main.import_validated_outbreaks",
            return_value=mock_results,
        ),
        patch(
            "app.ingestion.import_report.IMPORT_REPORT_PATH",
            tmp_path,
        ),
    ):
        with csv_path.open("rb") as file:
            response = client.post(
                "/outbreaks/upload-and-import",
                files={
                    "file": (
                        "sample_outbreaks.csv",
                        file,
                        "text/csv",
                    )
                },
            )

    assert response.status_code == 200

    data = response.json()

    assert data["import_summary"]["imported"] == 3
    assert data["import_report"]["report_persistence"]["status"] == "failed"
    assert data["import_report"]["report_persistence"]["warning"]
