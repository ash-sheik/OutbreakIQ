
"""Database persistence and retrieval for investigation briefs."""

import json

from app.database import get_db_connection


class BriefStateConflictError(RuntimeError):
    """Raised when a brief cannot make the requested status transition."""


def create_pending_brief(
    alert_id: int,
    model_name: str,
    prompt_version: str,
    evidence_payload: dict,
) -> int:
    """Create a pending brief or retrieve its existing record."""

    connection = get_db_connection()
    cursor = None

    try:
        cursor = connection.cursor()

        cursor.execute(
            """
            INSERT INTO investigation_briefs (
                alert_id,
                status,
                model_name,
                prompt_version,
                evidence_payload,
                attempt_count
            )
            VALUES (%s, 'pending', %s, %s, %s, 0)
            ON DUPLICATE KEY UPDATE
                brief_id = LAST_INSERT_ID(brief_id)
            """,
            (
                alert_id,
                model_name,
                prompt_version,
                json.dumps(evidence_payload, default=str),
            ),
        )

        brief_id = cursor.lastrowid
        connection.commit()
        return brief_id

    except Exception:
        connection.rollback()
        raise

    finally:
        if cursor is not None:
            cursor.close()
        connection.close()


def get_brief_by_id(brief_id: int) -> dict | None:
    """Retrieve one investigation brief."""

    connection = get_db_connection()
    cursor = None

    try:
        cursor = connection.cursor(dictionary=True)

        cursor.execute(
            """
            SELECT *
            FROM investigation_briefs
            WHERE brief_id = %s
            """,
            (brief_id,),
        )

        return cursor.fetchone()

    finally:
        if cursor is not None:
            cursor.close()
        connection.close()


def get_brief_by_alert(
    alert_id: int,
    model_name: str | None = None,
    prompt_version: str | None = None,
) -> dict | None:
    """Retrieve a brief associated with an alert."""

    filters = ["alert_id = %s"]
    values = [alert_id]

    if model_name is not None:
        filters.append("model_name = %s")
        values.append(model_name)

    if prompt_version is not None:
        filters.append("prompt_version = %s")
        values.append(prompt_version)

    query = f"""
        SELECT *
        FROM investigation_briefs
        WHERE {' AND '.join(filters)}
        ORDER BY brief_id DESC
        LIMIT 1
    """

    connection = get_db_connection()
    cursor = None

    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(query, tuple(values))
        return cursor.fetchone()

    finally:
        if cursor is not None:
            cursor.close()
        connection.close()


def mark_brief_attempt(
    brief_id: int,
    retry_failed: bool = False,
) -> bool:
    """Atomically claim a brief for generation."""

    if retry_failed:
        allowed_state = "status = 'failed' AND attempt_count > 0"
    else:
        allowed_state = "status = 'pending' AND attempt_count = 0"

    connection = get_db_connection()
    cursor = None

    try:
        cursor = connection.cursor()

        cursor.execute(
            f"""
            UPDATE investigation_briefs
            SET
                status = 'pending',
                attempt_count = attempt_count + 1,
                failure_details = NULL,
                brief_response = NULL,
                generated_at = NULL
            WHERE brief_id = %s
              AND {allowed_state}
            """,
            (brief_id,),
        )

        if cursor.rowcount != 1:
            raise BriefStateConflictError(
                "The investigation brief cannot be claimed. "
                "It may already be generating, or its status "
                "does not permit this attempt."
            )

        connection.commit()
        return True

    except Exception:
        connection.rollback()
        raise

    finally:
        if cursor is not None:
            cursor.close()
        connection.close()


def mark_brief_generated(
    brief_id: int,
    brief_response: dict,
) -> None:
    """Persist a response only for an actively pending attempt."""

    connection = get_db_connection()
    cursor = None

    try:
        cursor = connection.cursor()

        cursor.execute(
            """
            UPDATE investigation_briefs
            SET
                status = 'generated',
                brief_response = %s,
                failure_details = NULL,
                generated_at = CURRENT_TIMESTAMP(6)
            WHERE brief_id = %s
              AND status = 'pending'
              AND attempt_count > 0
            """,
            (
                json.dumps(brief_response, default=str),
                brief_id,
            ),
        )

        if cursor.rowcount != 1:
            raise BriefStateConflictError(
                "The investigation brief cannot be marked generated "
                "because it is not in an active pending attempt."
            )

        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        if cursor is not None:
            cursor.close()
        connection.close()


def mark_brief_failed(
    brief_id: int,
    failure_details: str,
) -> None:
    """Mark an actively pending generation attempt as failed."""

    connection = get_db_connection()
    cursor = None

    try:
        cursor = connection.cursor()

        cursor.execute(
            """
            UPDATE investigation_briefs
            SET
                status = 'failed',
                failure_details = %s,
                generated_at = NULL
            WHERE brief_id = %s
              AND status = 'pending'
              AND attempt_count > 0
            """,
            (failure_details[:5000], brief_id),
        )

        if cursor.rowcount != 1:
            raise BriefStateConflictError(
                "The investigation brief cannot be marked failed "
                "because it is not in an active pending attempt."
            )

        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        if cursor is not None:
            cursor.close()
        connection.close()


def recover_abandoned_pending_brief(
    brief_id: int,
    minimum_age_minutes: int = 60,
) -> None:
    """Explicit operator recovery of an old pending attempt.

    Never called automatically. An age threshold is a safeguard, not proof that
    a worker has stopped; verify the original worker is no longer running.
    """

    if minimum_age_minutes < 60:
        raise ValueError("minimum_age_minutes must be at least 60")

    connection = get_db_connection()
    cursor = None

    try:
        cursor = connection.cursor()

        cursor.execute(
            """
            UPDATE investigation_briefs
            SET status = 'failed',
                failure_details = 'Operator recovered abandoned pending attempt',
                generated_at = NULL
            WHERE brief_id = %s
              AND status = 'pending'
              AND attempt_count > 0
              AND updated_at < DATE_SUB(NOW(), INTERVAL %s MINUTE)
            """,
            (brief_id, minimum_age_minutes),
        )

        if cursor.rowcount != 1:
            raise BriefStateConflictError(
                "Brief was not an eligible aged pending attempt; no change made."
            )

        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        if cursor is not None:
            cursor.close()
        connection.close()
