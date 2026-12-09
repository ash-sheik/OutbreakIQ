
import json
from unittest.mock import MagicMock, patch

import pytest

from app.repositories import investigation_brief_repository as repository


@pytest.fixture
def mock_db():
    connection = MagicMock()
    cursor = MagicMock()

    connection.cursor.return_value = cursor

    with patch.object(
        repository,
        "get_db_connection",
        return_value=connection,
    ):
        yield connection, cursor


def test_create_pending_brief(mock_db):
    connection, cursor = mock_db

    evidence = {
        "alert_id": 1,
        "observed_value": "100",
    }
    cursor.lastrowid = 5

    brief_id = repository.create_pending_brief(
        alert_id=1,
        model_name="gemini-test",
        prompt_version="v1",
        evidence_payload=evidence,
    )

    assert brief_id == 5
    assert cursor.execute.called
    assert connection.commit.called

    query, parameters = cursor.execute.call_args[0]

    assert "ON DUPLICATE KEY UPDATE" in query
    assert "LAST_INSERT_ID(brief_id)" in query
    assert json.loads(parameters[3]) == evidence

    cursor.close.assert_called_once()
    connection.close.assert_called_once()


def test_create_pending_brief_does_not_overwrite_existing_snapshot(
    mock_db,
):
    connection, cursor = mock_db

    cursor.lastrowid = 12

    repository.create_pending_brief(
        alert_id=1,
        model_name="gemini-test",
        prompt_version="v1",
        evidence_payload={"new_snapshot": True},
    )

    query, _ = cursor.execute.call_args[0]

    duplicate_clause = query.split(
        "ON DUPLICATE KEY UPDATE",
        maxsplit=1,
    )[1]

    assert "evidence_payload" not in duplicate_clause
    assert "brief_response" not in duplicate_clause
    assert connection.commit.called


def test_create_pending_brief_rolls_back_on_error(mock_db):
    connection, cursor = mock_db

    cursor.execute.side_effect = RuntimeError("Database error")

    with pytest.raises(RuntimeError):
        repository.create_pending_brief(
            alert_id=1,
            model_name="gemini-test",
            prompt_version="v1",
            evidence_payload={},
        )

    connection.rollback.assert_called_once()
    connection.commit.assert_not_called()
    cursor.close.assert_called_once()
    connection.close.assert_called_once()


def test_get_brief_by_id(mock_db):
    _, cursor = mock_db

    expected = {
        "brief_id": 5,
        "alert_id": 1,
        "status": "pending",
    }

    cursor.fetchone.return_value = expected

    result = repository.get_brief_by_id(5)

    assert result == expected
    cursor.execute.assert_called_once()

    assert "WHERE brief_id = %s" in cursor.execute.call_args[0][0]
    assert cursor.execute.call_args[0][1] == (5,)


def test_get_brief_by_alert_with_filters(mock_db):
    _, cursor = mock_db

    expected = {
        "brief_id": 5,
        "alert_id": 1,
    }

    cursor.fetchone.return_value = expected

    result = repository.get_brief_by_alert(
        alert_id=1,
        model_name="gemini-test",
        prompt_version="v1",
    )

    assert result == expected

    query, parameters = cursor.execute.call_args[0]

    assert "alert_id = %s" in query
    assert "model_name = %s" in query
    assert "prompt_version = %s" in query
    assert parameters == (1, "gemini-test", "v1")


def test_get_brief_by_alert_returns_none_when_not_found(mock_db):
    _, cursor = mock_db

    cursor.fetchone.return_value = None

    result = repository.get_brief_by_alert(alert_id=1)

    assert result is None


def test_mark_brief_attempt(mock_db):
    connection, cursor = mock_db
    cursor.rowcount = 1

    result = repository.mark_brief_attempt(5)

    assert result is True

    query, parameters = cursor.execute.call_args[0]

    assert "attempt_count = attempt_count + 1" in query
    assert "status = 'pending'" in query
    assert "attempt_count = 0" in query
    assert parameters == (5,)

    connection.commit.assert_called_once()


def test_mark_brief_attempt_retry_failed(mock_db):
    connection, cursor = mock_db
    cursor.rowcount = 1

    result = repository.mark_brief_attempt(
        5,
        retry_failed=True,
    )

    assert result is True

    query, parameters = cursor.execute.call_args[0]

    assert "status = 'failed'" in query
    assert "attempt_count > 0" in query
    assert "attempt_count = attempt_count + 1" in query
    assert "failure_details = NULL" in query
    assert "brief_response = NULL" in query
    assert "generated_at = NULL" in query
    assert parameters == (5,)

    connection.commit.assert_called_once()


def test_mark_brief_attempt_conflict(mock_db):
    connection, cursor = mock_db
    cursor.rowcount = 0

    with pytest.raises(repository.BriefStateConflictError):
        repository.mark_brief_attempt(5)

    connection.rollback.assert_called_once()
    connection.commit.assert_not_called()


def test_mark_brief_generated(mock_db):
    connection, cursor = mock_db
    cursor.rowcount = 1

    response = {
        "observations": ["Increase detected"],
    }

    repository.mark_brief_generated(5, response)

    query, parameters = cursor.execute.call_args[0]

    assert "status = 'generated'" in query
    assert "AND status = 'pending'" in query
    assert "attempt_count > 0" in query
    assert json.loads(parameters[0]) == response
    assert parameters[1] == 5

    connection.commit.assert_called_once()


def test_mark_brief_generated_conflict(mock_db):
    connection, cursor = mock_db
    cursor.rowcount = 0

    with pytest.raises(repository.BriefStateConflictError):
        repository.mark_brief_generated(
            5,
            {"observations": ["Test"]},
        )

    connection.rollback.assert_called_once()
    connection.commit.assert_not_called()


def test_mark_brief_failed(mock_db):
    connection, cursor = mock_db
    cursor.rowcount = 1

    repository.mark_brief_failed(
        5,
        "Generation request failed",
    )

    query, parameters = cursor.execute.call_args[0]

    assert "status = 'failed'" in query
    assert "AND status = 'pending'" in query
    assert "attempt_count > 0" in query
    assert parameters == ("Generation request failed", 5)

    connection.commit.assert_called_once()


def test_mark_brief_failed_truncates_failure_details(mock_db):
    connection, cursor = mock_db
    cursor.rowcount = 1

    failure_details = "X" * 6000

    repository.mark_brief_failed(
        5,
        failure_details,
    )

    _, parameters = cursor.execute.call_args[0]

    assert len(parameters[0]) == 5000


def test_mark_brief_generated_rolls_back_on_error(mock_db):
    connection, cursor = mock_db

    cursor.execute.side_effect = RuntimeError("Database error")

    with pytest.raises(RuntimeError):
        repository.mark_brief_generated(
            5,
            {"observations": ["Test"]},
        )

    connection.rollback.assert_called_once()
    connection.commit.assert_not_called()


def test_recover_pending_brief_rejects_short_age():
    with pytest.raises(ValueError, match="at least 60"):
        repository.recover_abandoned_pending_brief(
            brief_id=5,
            minimum_age_minutes=30,
        )


def test_recover_abandoned_pending_brief(mock_db):
    connection, cursor = mock_db
    cursor.rowcount = 1

    repository.recover_abandoned_pending_brief(
        brief_id=5,
        minimum_age_minutes=90,
    )

    query, parameters = cursor.execute.call_args[0]

    assert "status = 'failed'" in query
    assert "status = 'pending'" in query
    assert "attempt_count > 0" in query
    assert "updated_at < DATE_SUB" in query
    assert parameters == (5, 90)

    connection.commit.assert_called_once()


def test_recover_abandoned_pending_brief_conflict(mock_db):
    connection, cursor = mock_db
    cursor.rowcount = 0

    with pytest.raises(repository.BriefStateConflictError):
        repository.recover_abandoned_pending_brief(
            brief_id=5,
            minimum_age_minutes=60,
        )

    connection.rollback.assert_called_once()
    connection.commit.assert_not_called()


def test_recover_abandoned_pending_brief_rolls_back_on_error(
    mock_db,
):
    connection, cursor = mock_db

    cursor.execute.side_effect = RuntimeError("Database error")

    with pytest.raises(RuntimeError):
        repository.recover_abandoned_pending_brief(
            brief_id=5,
            minimum_age_minutes=60,
        )

    connection.rollback.assert_called_once()
    connection.commit.assert_not_called()
