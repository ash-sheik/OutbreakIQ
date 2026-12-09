from datetime import date
from unittest.mock import MagicMock, patch

import pytest

from app.repositories import trend_repository as repository


def make_mock_db():
    connection = MagicMock()
    cursor = MagicMock()
    connection.cursor.return_value = cursor
    return connection, cursor


def test_get_historical_weekly_observations():
    connection, cursor = make_mock_db()

    expected = [
        {
            "disease": "Dengue",
            "state": "Kerala",
            "district": "Kasaragod",
            "reporting_week": "2025-W48",
            "observed_cases": 40,
            "observed_deaths": 1,
        }
    ]
    cursor.fetchall.return_value = expected

    with patch.object(
        repository,
        "get_db_connection",
        return_value=connection,
    ):
        result = repository.get_historical_weekly_observations(
            disease="Dengue",
            state="Kerala",
            district="Kasaragod",
            date_before=date(2026, 1, 1),
        )

    assert result == expected

    query, parameters = cursor.execute.call_args[0]

    assert "reporting_date IS NOT NULL" in query
    assert "disease = %s" in query
    assert "state = %s" in query
    assert "district = %s" in query
    assert "reporting_date < %s" in query
    assert parameters == (
        "Dengue",
        "Kerala",
        "Kasaragod",
        date(2026, 1, 1),
    )

    assert "GROUP BY" in query
    assert "ORDER BY" in query
    cursor.close.assert_called_once()
    connection.close.assert_called_once()


def test_historical_observations_without_filters():
    connection, cursor = make_mock_db()
    cursor.fetchall.return_value = []

    with patch.object(
        repository,
        "get_db_connection",
        return_value=connection,
    ):
        result = repository.get_historical_weekly_observations()

    assert result == []

    query, parameters = cursor.execute.call_args[0]

    assert "reporting_date IS NOT NULL" in query
    assert "reporting_date < %s" not in query
    assert parameters == ()


def test_get_weekly_observations_preserves_date_filters():
    connection, cursor = make_mock_db()
    cursor.fetchall.return_value = []

    with patch.object(
        repository,
        "get_db_connection",
        return_value=connection,
    ):
        result = repository.get_weekly_observations(
            disease="Dengue",
            date_from=date(2026, 1, 1),
            date_to=date(2026, 1, 31),
        )

    assert result == []

    query, parameters = cursor.execute.call_args[0]

    assert "disease = %s" in query
    assert "reporting_date >= %s" in query
    assert "reporting_date <= %s" in query
    assert parameters == (
        "Dengue",
        date(2026, 1, 1),
        date(2026, 1, 31),
    )


def test_historical_query_closes_connection_on_error():
    connection, cursor = make_mock_db()
    cursor.execute.side_effect = RuntimeError("Database error")

    with patch.object(
        repository,
        "get_db_connection",
        return_value=connection,
    ):
        with pytest.raises(RuntimeError, match="Database error"):
            repository.get_historical_weekly_observations()

    cursor.close.assert_called_once()
    connection.close.assert_called_once()


def test_get_outbreak_records_for_weeks():
    connection, cursor = make_mock_db()

    expected = [
        {
            "record_id": 101,
            "unique_id": "KL/KSD/2026/001",
            "disease": "Dengue",
            "state": "Kerala",
            "district": "Kasaragod",
            "reporting_date": date(2026, 1, 6),
            "reporting_week_start": date(2026, 1, 5),
            "cases": 10,
            "deaths": 0,
        }
    ]
    cursor.fetchall.return_value = expected

    with patch.object(
        repository,
        "get_db_connection",
        return_value=connection,
    ):
        result = repository.get_outbreak_records_for_weeks(
            disease="Dengue",
            state="Kerala",
            district="Kasaragod",
            week_starts=[
                date(2026, 1, 5),
                date(2025, 12, 29),
            ],
        )

    assert result == expected

    query, parameters = cursor.execute.call_args[0]

    assert "record_id" in query
    assert "unique_id" in query
    assert "reporting_week_start" in query
    assert "disease = %s" in query
    assert "state = %s" in query
    assert "district = %s" in query
    assert "GROUP BY" not in query
    assert "ORDER BY reporting_date, record_id" in query

    assert parameters == (
        "Dengue",
        "Kerala",
        "Kasaragod",
        date(2025, 12, 29),
        date(2026, 1, 5),
        date(2026, 1, 5),
        date(2026, 1, 12),
    )

    cursor.close.assert_called_once()
    connection.close.assert_called_once()


def test_get_outbreak_records_for_empty_weeks_skips_database():
    with patch.object(
        repository,
        "get_db_connection",
    ) as mock_connection:
        result = repository.get_outbreak_records_for_weeks(
            disease="Dengue",
            state="Kerala",
            district="Kasaragod",
            week_starts=[],
        )

    assert result == []
    mock_connection.assert_not_called()


def test_get_outbreak_records_closes_connection_on_error():
    connection, cursor = make_mock_db()
    cursor.execute.side_effect = RuntimeError("Database error")

    with patch.object(
        repository,
        "get_db_connection",
        return_value=connection,
    ):
        with pytest.raises(RuntimeError, match="Database error"):
            repository.get_outbreak_records_for_weeks(
                disease="Dengue",
                state="Kerala",
                district="Kasaragod",
                week_starts=[date(2026, 1, 5)],
            )

    cursor.close.assert_called_once()
    connection.close.assert_called_once()
