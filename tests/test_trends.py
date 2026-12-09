
from datetime import date
from unittest.mock import patch

from app.analytics import trends
from app.models.trend import TrendFilters


def make_observation(
    week,
    week_start,
    cases,
    deaths=0,
    disease="Dengue",
    state="Kerala",
    district="Kasaragod",
):
    return {
        "disease": disease,
        "state": state,
        "district": district,
        "reporting_week": week,
        "reporting_week_start": date.fromisoformat(week_start),
        "observed_cases": cases,
        "observed_deaths": deaths,
    }


def test_historical_weeks_are_used_for_baseline():
    historical = [
        make_observation("2025-W49", "2025-12-01", 40),
        make_observation("2025-W50", "2025-12-08", 50),
        make_observation("2025-W51", "2025-12-15", 60),
        make_observation("2025-W52", "2025-12-22", 50),
    ]

    requested = [
        make_observation("2026-W01", "2025-12-29", 100),
    ]

    filters = TrendFilters(
        date_from=date(2025, 12, 29),
        lookback_periods=4,
        minimum_baseline_periods=4,
    )

    with (
        patch(
            "app.analytics.trends.get_weekly_observations",
            return_value=requested,
        ),
        patch(
            "app.analytics.trends.get_historical_weekly_observations",
            return_value=historical,
        ) as historical_query,
    ):
        result = trends.calculate_trends(filters)

    assert len(result) == 1
    assert result[0]["observed_cases"] == 100
    assert result[0]["baseline_available"] is True
    assert result[0]["baseline_cases"] == 50
    assert result[0]["case_change"] == 50
    assert result[0]["case_percentage_change"] == 100

    assert len(result[0]["baseline_evidence"]) == 4
    assert result[0]["baseline_evidence"][0]["cases"] == 40

    historical_query.assert_called_once()


def test_historical_weeks_are_not_returned_as_trend_points():
    historical = [
        make_observation("2025-W49", "2025-12-01", 40),
        make_observation("2025-W50", "2025-12-08", 50),
        make_observation("2025-W51", "2025-12-15", 60),
        make_observation("2025-W52", "2025-12-22", 50),
    ]

    requested = [
        make_observation("2026-W01", "2025-12-29", 100),
        make_observation("2026-W02", "2026-01-05", 120),
    ]

    filters = TrendFilters(
        date_from=date(2025, 12, 29),
        lookback_periods=4,
        minimum_baseline_periods=4,
    )

    with (
        patch(
            "app.analytics.trends.get_weekly_observations",
            return_value=requested,
        ),
        patch(
            "app.analytics.trends.get_historical_weekly_observations",
            return_value=historical,
        ),
    ):
        result = trends.calculate_trends(filters)

    assert len(result) == 2

    returned_weeks = [
        point["reporting_week"] for point in result
    ]

    assert returned_weeks == ["2026-W01", "2026-W02"]


def test_partial_week_before_date_from_is_excluded_from_baseline():
    historical = [
        make_observation("2025-W52", "2025-12-22", 50),
    ]

    requested = [
        make_observation("2026-W01", "2025-12-29", 100),
    ]

    filters = TrendFilters(
        date_from=date(2025, 12, 30),
        lookback_periods=4,
        minimum_baseline_periods=1,
    )

    with (
        patch(
            "app.analytics.trends.get_weekly_observations",
            return_value=requested,
        ),
        patch(
            "app.analytics.trends.get_historical_weekly_observations",
            return_value=historical,
        ) as historical_query,
    ):
        result = trends.calculate_trends(filters)

    assert len(result) == 1
    assert result[0]["baseline_available"] is True
    assert result[0]["baseline_cases"] == 50

    historical_query.assert_called_once_with(
        disease=None,
        state=None,
        district=None,
        date_before=date(2025, 12, 29),
    )


def test_historical_query_not_called_without_date_from():
    observations = [
        make_observation("2026-W01", "2025-12-29", 10),
        make_observation("2026-W02", "2026-01-05", 20),
    ]

    filters = TrendFilters(
        lookback_periods=1,
        minimum_baseline_periods=1,
    )

    with (
        patch(
            "app.analytics.trends.get_weekly_observations",
            return_value=observations,
        ),
        patch(
            "app.analytics.trends.get_historical_weekly_observations",
        ) as historical_query,
    ):
        result = trends.calculate_trends(filters)

    historical_query.assert_not_called()

    assert len(result) == 2
    assert result[0]["baseline_available"] is False
    assert result[1]["baseline_available"] is True
    assert result[1]["baseline_cases"] == 10


def test_insufficient_history_returns_unavailable_baseline():
    historical = [
        make_observation("2025-W52", "2025-12-22", 50),
    ]

    requested = [
        make_observation("2026-W01", "2025-12-29", 100),
    ]

    filters = TrendFilters(
        date_from=date(2025, 12, 29),
        lookback_periods=4,
        minimum_baseline_periods=2,
    )

    with (
        patch(
            "app.analytics.trends.get_weekly_observations",
            return_value=requested,
        ),
        patch(
            "app.analytics.trends.get_historical_weekly_observations",
            return_value=historical,
        ),
    ):
        result = trends.calculate_trends(filters)

    assert len(result) == 1
    assert result[0]["baseline_available"] is False
    assert result[0]["baseline_cases"] is None
    assert result[0]["case_change"] is None
    assert result[0]["case_percentage_change"] is None
    assert any(
        "Insufficient prior reporting weeks" in limitation
        for limitation in result[0]["limitations"]
    )


def test_zero_baseline_has_undefined_percentage_change():
    historical = [
        make_observation("2025-W52", "2025-12-22", 0),
    ]

    requested = [
        make_observation("2026-W01", "2025-12-29", 10),
    ]

    filters = TrendFilters(
        date_from=date(2025, 12, 29),
        lookback_periods=1,
        minimum_baseline_periods=1,
    )

    with (
        patch(
            "app.analytics.trends.get_weekly_observations",
            return_value=requested,
        ),
        patch(
            "app.analytics.trends.get_historical_weekly_observations",
            return_value=historical,
        ),
    ):
        result = trends.calculate_trends(filters)

    assert len(result) == 1
    assert result[0]["baseline_available"] is True
    assert result[0]["baseline_cases"] == 0
    assert result[0]["case_change"] == 10
    assert result[0]["case_percentage_change"] is None
    assert any(
        "historical baseline is zero" in limitation
        for limitation in result[0]["limitations"]
    )
