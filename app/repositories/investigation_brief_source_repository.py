"""Read-only access to outbreak rows for Module 06 source lineage."""

from datetime import date

from app.database import get_db_connection


def get_outbreak_records_for_period(
    disease: str,
    state: str,
    district: str,
    period_start: date,
    period_end: date,
) -> list[dict]:
    """Return the source outbreak records in one reporting period.

    This repository is intentionally read-only and is owned by Module 06.
    It does not change the Module 03 trend query or Module 04 alert records.
    """

    connection = get_db_connection()
    cursor = None

    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT
                record_id,
                unique_id,
                disease,
                state,
                district,
                cases,
                deaths,
                reporting_date,
                source_pdf_file,
                source_page,
                source_table_number
            FROM outbreaks
            WHERE disease = %s
              AND state = %s
              AND district = %s
              AND reporting_date >= %s
              AND reporting_date <= %s
            ORDER BY reporting_date, record_id
            """,
            (disease, state, district, period_start, period_end),
        )
        return cursor.fetchall()
    finally:
        if cursor is not None:
            cursor.close()
        connection.close()
