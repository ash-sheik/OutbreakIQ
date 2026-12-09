
"""Read-only aggregates and source records used by trend analysis."""

from datetime import date, timedelta

from app.database import get_db_connection


def _fetch_weekly_observations(
    filters: list[str],
    values: list,
) -> list[dict]:
    """Execute a parameterized weekly aggregation query."""

    query = f"""
        SELECT
            disease,
            state,
            district,
            DATE_FORMAT(
                DATE_SUB(reporting_date, INTERVAL WEEKDAY(reporting_date) DAY),
                '%x-W%v'
            ) AS reporting_week,
            DATE_SUB(reporting_date, INTERVAL WEEKDAY(reporting_date) DAY)
                AS reporting_week_start,
            SUM(cases) AS observed_cases,
            SUM(deaths) AS observed_deaths
        FROM outbreaks
        WHERE {' AND '.join(filters)}
        GROUP BY disease, state, district, reporting_week, reporting_week_start
        ORDER BY disease, state, district, reporting_week_start
    """

    connection = get_db_connection()
    cursor = None

    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(query, tuple(values))
        return cursor.fetchall()

    finally:
        if cursor is not None:
            cursor.close()
        connection.close()


def _build_group_filters(
    disease: str | None = None,
    state: str | None = None,
    district: str | None = None,
) -> tuple[list[str], list]:
    """Build parameterized disease and location filters."""

    filters = ["reporting_date IS NOT NULL"]
    values = []

    for column, value in (
        ("disease", disease),
        ("state", state),
        ("district", district),
    ):
        if value is not None:
            filters.append(f"{column} = %s")
            values.append(value)

    return filters, values


def get_weekly_observations(
    disease: str | None = None,
    state: str | None = None,
    district: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[dict]:
    """Retrieve weekly observations within the requested date range."""

    filters, values = _build_group_filters(
        disease=disease,
        state=state,
        district=district,
    )

    if date_from is not None:
        filters.append("reporting_date >= %s")
        values.append(date_from)

    if date_to is not None:
        filters.append("reporting_date <= %s")
        values.append(date_to)

    return _fetch_weekly_observations(filters, values)


def get_historical_weekly_observations(
    disease: str | None = None,
    state: str | None = None,
    district: str | None = None,
    date_before: date | None = None,
) -> list[dict]:
    """Retrieve historical weekly observations before the requested period.

    These observations are intended for baseline calculations and should
    not be returned as requested-period trend points.
    """

    filters, values = _build_group_filters(
        disease=disease,
        state=state,
        district=district,
    )

    if date_before is not None:
        filters.append("reporting_date < %s")
        values.append(date_before)

    return _fetch_weekly_observations(filters, values)


def get_outbreak_records_for_weeks(
    disease: str,
    state: str,
    district: str,
    week_starts: list[date],
) -> list[dict]:
    """Retrieve individual outbreak records for specified reporting weeks.

    Each reporting week is represented by its Monday start date.
    The query returns the underlying records, not weekly aggregates.
    """

    unique_week_starts = sorted(set(week_starts))

    if not unique_week_starts:
        return []

    filters, values = _build_group_filters(
        disease=disease,
        state=state,
        district=district,
    )

    week_conditions = []

    for week_start in unique_week_starts:
        week_end = week_start + timedelta(days=7)

        week_conditions.append(
            "(reporting_date >= %s AND reporting_date < %s)"
        )
        values.extend([week_start, week_end])

    filters.append(f"({' OR '.join(week_conditions)})")

    query = f"""
        SELECT
            record_id,
            unique_id,
            disease,
            state,
            district,
            reporting_date,
            DATE_SUB(
                reporting_date,
                INTERVAL WEEKDAY(reporting_date) DAY
            ) AS reporting_week_start,
            cases,
            deaths
        FROM outbreaks
        WHERE {' AND '.join(filters)}
        ORDER BY reporting_date, record_id
    """

    connection = get_db_connection()
    cursor = None

    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(query, tuple(values))
        return cursor.fetchall()

    finally:
        if cursor is not None:
            cursor.close()
        connection.close()
