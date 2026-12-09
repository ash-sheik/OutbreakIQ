
from datetime import date

from app.database import get_db_connection
from app.models.outbreak import Outbreak


INSERT_OUTBREAK_QUERY = """
    INSERT INTO outbreaks (
        unique_id,
        state,
        district,
        disease,
        cases,
        deaths,
        outbreak_start_date,
        reporting_date,
        status,
        comments,
        data_quality_note,
        source_pdf_file,
        source_week,
        source_page,
        source_table_number
    )
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""


def outbreak_values(outbreak: Outbreak) -> tuple:
    return (
        outbreak.unique_id,
        outbreak.state,
        outbreak.district,
        outbreak.disease,
        outbreak.cases,
        outbreak.deaths,
        outbreak.outbreak_start_date,
        outbreak.reporting_date,
        outbreak.status,
        outbreak.comments,
        outbreak.data_quality_note,
        outbreak.source_pdf_file,
        outbreak.source_week,
        outbreak.source_page,
        outbreak.source_table_number
    )


def save_outbreak(outbreak: Outbreak):
    connection = get_db_connection()
    cursor = None

    try:
        cursor = connection.cursor()

        cursor.execute(INSERT_OUTBREAK_QUERY, outbreak_values(outbreak))
        connection.commit()

        return outbreak.unique_id

    except Exception:
        connection.rollback()
        raise

    finally:
        if cursor is not None:
            cursor.close()
        connection.close()


def save_outbreaks(outbreaks: list[Outbreak]):
    """Save multiple outbreaks with one connection and one final commit."""
    connection = get_db_connection()
    cursor = None
    outcomes = []

    try:
        cursor = connection.cursor()

        for outbreak in outbreaks:
            try:
                cursor.execute(INSERT_OUTBREAK_QUERY, outbreak_values(outbreak))
                outcomes.append((outbreak, None))
            except Exception as error:
                outcomes.append((outbreak, error))

        connection.commit()
        return outcomes

    except Exception:
        connection.rollback()
        raise

    finally:
        if cursor is not None:
            cursor.close()
        connection.close()


def get_all_outbreaks():
    """Retrieve all outbreaks (legacy, unpaginated function)."""
    connection = get_db_connection()
    cursor = None

    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute("SELECT * FROM outbreaks")
        return cursor.fetchall()

    finally:
        if cursor is not None:
            cursor.close()
        connection.close()


def get_filtered_outbreaks(
    disease: str | None = None,
    state: str | None = None,
    district: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[dict], int]:
    """Retrieve filtered outbreaks and total matching count."""

    if not 1 <= limit <= 500:
        raise ValueError("limit must be between 1 and 500")

    if offset < 0:
        raise ValueError("offset cannot be negative")

    if date_from is not None and date_to is not None:
        if date_from > date_to:
            raise ValueError(
                "date_from must be earlier than or equal to date_to"
            )

    filters = []
    values = []

    for column, value in (
        ("disease", disease),
        ("state", state),
        ("district", district),
    ):
        if value is not None:
            filters.append(f"{column} = %s")
            values.append(value)

    if date_from is not None:
        filters.append("reporting_date >= %s")
        values.append(date_from)

    if date_to is not None:
        filters.append("reporting_date <= %s")
        values.append(date_to)

    where_clause = (
        f"WHERE {' AND '.join(filters)}" if filters else ""
    )

    count_query = f"""
        SELECT COUNT(*) AS total_records
        FROM outbreaks
        {where_clause}
    """

    data_query = f"""
        SELECT *
        FROM outbreaks
        {where_clause}
        ORDER BY reporting_date DESC, record_id DESC
        LIMIT %s OFFSET %s
    """

    connection = get_db_connection()
    cursor = None

    try:
        cursor = connection.cursor(dictionary=True)

        cursor.execute(count_query, tuple(values))
        count_result = cursor.fetchone()
        total_records = count_result["total_records"]

        cursor.execute(
            data_query,
            tuple(values + [limit, offset]),
        )
        outbreaks = cursor.fetchall()

        return outbreaks, total_records

    finally:
        if cursor is not None:
            cursor.close()
        connection.close()


def get_outbreak_by_id(unique_id: str):
    connection = get_db_connection()
    cursor = None

    try:
        cursor = connection.cursor(dictionary=True)

        query = """
            SELECT *
            FROM outbreaks
            WHERE unique_id = %s
        """

        cursor.execute(query, (unique_id,))
        return cursor.fetchone()

    finally:
        if cursor is not None:
            cursor.close()
        connection.close()
