from unittest.mock import MagicMock, patch

from app.repositories import investigation_brief_source_repository as repository


def test_source_repository_uses_parameterized_read_only_query():
    connection = MagicMock()
    cursor = MagicMock()
    cursor.fetchall.return_value = [{"record_id": 7, "unique_id": "U-7"}]
    connection.cursor.return_value = cursor

    with patch.object(repository, "get_db_connection", return_value=connection):
        rows = repository.get_outbreak_records_for_period(
            "Dengue", "Kerala", "Kasaragod", "2024-08-19", "2024-08-25"
        )

    assert rows == [{"record_id": 7, "unique_id": "U-7"}]
    query, params = cursor.execute.call_args.args
    normalized_query = " ".join(query.lower().split())
    assert normalized_query.startswith("select")
    assert "from outbreaks" in normalized_query
    assert "record_id" in normalized_query
    assert "reporting_date >= %s" in normalized_query
    assert "reporting_date <= %s" in normalized_query
    assert "insert " not in normalized_query
    assert "update " not in normalized_query
    assert "delete " not in normalized_query
    assert params == ("Dengue", "Kerala", "Kasaragod", "2024-08-19", "2024-08-25")
    cursor.close.assert_called_once()
    connection.close.assert_called_once()
