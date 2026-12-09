
from datetime import date
from unittest.mock import MagicMock, patch

import pytest

from app.repositories import outbreak_repository as repository


def make_mock_db():
    connection = MagicMock()
    cursor = MagicMock()
    connection.cursor.return_value = cursor
    return connection, cursor


def test_get_filtered_outbreaks_with_all_filters():
    connection, cursor = make_mock_db()

    expected_outbreaks = [
        {"record_id": 10, "disease": "Dengue"}
    ]

    cursor.fetchone.return_value = {"total_records": 25}
    cursor.fetchall.return_value = expected_outbreaks

    with patch.object(
        repository,
        "get_db_connection",
        return_value=connection,
    ):
        outbreaks, total = repository.get_filtered_outbreaks(
            disease="Dengue",
            state="Kerala",
            district="Kasaragod",
            date_from=date(2026, 1, 1),
            date_to=date(2026, 1, 31),
            limit=10,
            offset=20,
        )

    assert outbreaks == expected_outbreaks
    assert total == 25

    count_query, count_parameters = cursor.execute.call_args_list[0][0]
    data_query, data_parameters = cursor.execute.call_args_list[1][0]

    assert "COUNT(*)" in count_query
    assert "disease = %s" in count_query
    assert "state = %s" in count_query
    assert "district = %s" in count_query
    assert "reporting_date >= %s" in count_query
    assert "reporting_date <= %s" in count_query

    assert count_parameters == (
        "Dengue",
        "Kerala",
        "Kasaragod",
        date(2026, 1, 1),
        date(2026, 1, 31),
    )

    assert "ORDER BY reporting_date DESC, record_id DESC" in data_query
    assert "LIMIT %s OFFSET %s" in data_query

    assert data_parameters == (
        "Dengue",
        "Kerala",
        "Kasaragod",
        date(2026, 1, 1),
        date(2026, 1, 31),
        10,
        20,
    )

    cursor.close.assert_called_once()
    connection.close.assert_called_once()


def test_get_filtered_outbreaks_without_filters():
    connection, cursor = make_mock_db()

    cursor.fetchone.return_value = {"total_records": 50}
    cursor.fetchall.return_value = []

    with patch.object(
        repository,
        "get_db_connection",
        return_value=connection,
    ):
        outbreaks, total = repository.get_filtered_outbreaks()

    assert outbreaks == []
    assert total == 50

    count_query, count_parameters = cursor.execute.call_args_list[0][0]
    data_query, data_parameters = cursor.execute.call_args_list[1][0]

    assert "WHERE" not in count_query
    assert "WHERE" not in data_query
    assert count_parameters == ()
    assert data_parameters == (100, 0)


def test_get_filtered_outbreaks_rejects_invalid_limit():
    with pytest.raises(ValueError, match="limit"):
        repository.get_filtered_outbreaks(limit=501)


def test_get_filtered_outbreaks_rejects_negative_offset():
    with pytest.raises(ValueError, match="offset"):
        repository.get_filtered_outbreaks(offset=-1)


def test_get_filtered_outbreaks_rejects_invalid_date_range():
    with pytest.raises(ValueError, match="date_from"):
        repository.get_filtered_outbreaks(
            date_from=date(2026, 2, 1),
            date_to=date(2026, 1, 1),
        )


def test_get_filtered_outbreaks_closes_connection_on_error():
    connection, cursor = make_mock_db()
    cursor.execute.side_effect = RuntimeError("Database error")

    with patch.object(
        repository,
        "get_db_connection",
        return_value=connection,
    ):
        with pytest.raises(RuntimeError, match="Database error"):
            repository.get_filtered_outbreaks()

    cursor.close.assert_called_once()
    connection.close.assert_called_once()
