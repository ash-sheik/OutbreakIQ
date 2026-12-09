
import json

from app.ingestion import import_report


def sample_import_summary():
    return {
        "imported": 3,
        "duplicates": 1,
        "failed": 0,
        "errors": [],
    }


def test_save_import_report_successfully(tmp_path, monkeypatch):
    report_path = tmp_path / "import_reports.jsonl"

    monkeypatch.setattr(
        import_report,
        "IMPORT_REPORT_PATH",
        report_path,
    )

    report = import_report.save_import_report(
        source_filename="sample_outbreaks.csv",
        total_records=4,
        import_summary=sample_import_summary(),
        validation_errors=[],
    )

    assert report["imported"] == 3
    assert report["duplicates"] == 1
    assert report["report_persistence"]["status"] == "saved"

    saved_report = json.loads(
        report_path.read_text(encoding="utf-8").strip()
    )

    assert saved_report["source_filename"] == "sample_outbreaks.csv"
    assert saved_report["report_persistence"]["status"] == "saved"


def test_report_persistence_failure_is_non_fatal(
    tmp_path,
    monkeypatch,
):
    # Using a directory as the report file path causes open()
    # to raise an OSError on supported Windows/Python systems.
    monkeypatch.setattr(
        import_report,
        "IMPORT_REPORT_PATH",
        tmp_path,
    )

    report = import_report.save_import_report(
        source_filename="sample_outbreaks.csv",
        total_records=4,
        import_summary=sample_import_summary(),
        validation_errors=[],
    )

    assert report["imported"] == 3
    assert report["report_persistence"]["status"] == "failed"

    assert report["report_persistence"]["warning"] == (
        "The import completed, but the audit report "
        "could not be saved."
    )
