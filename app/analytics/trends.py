
"""Explainable historical trend calculations."""

from collections import defaultdict
from datetime import timedelta
from statistics import mean

from app.models.trend import TrendFilters
from app.repositories.trend_repository import (
    get_historical_weekly_observations,
    get_weekly_observations,
)


MISSING_DATE_LIMITATION = (
    "Records with a missing reporting date are excluded from weekly trends."
)


def calculate_trends(filters: TrendFilters) -> list[dict]:
    """Calculate trailing baselines using prior observed reporting weeks."""

    requested_observations = get_weekly_observations(
        disease=filters.disease,
        state=filters.state,
        district=filters.district,
        date_from=filters.date_from,
        date_to=filters.date_to,
    )

    historical_observations = []

    if filters.date_from is not None:
        # Exclude the partial week containing date_from from historical data.
        requested_week_start = (
            filters.date_from
            - timedelta(days=filters.date_from.weekday())
        )

        historical_observations = get_historical_weekly_observations(
            disease=filters.disease,
            state=filters.state,
            district=filters.district,
            date_before=requested_week_start,
        )

    observations_by_group = defaultdict(list)
    requested_week_keys = set()

    for observation in historical_observations:
        group_key = (
            observation["disease"],
            observation["state"],
            observation["district"],
        )
        observations_by_group[group_key].append(observation)

    for observation in requested_observations:
        group_key = (
            observation["disease"],
            observation["state"],
            observation["district"],
        )

        observations_by_group[group_key].append(observation)

        requested_week_keys.add(
            (group_key, observation["reporting_week_start"])
        )

    trend_points = []

    for group_key, group_observations in observations_by_group.items():
        group_observations.sort(
            key=lambda item: item["reporting_week_start"]
        )

        for index, observation in enumerate(group_observations):
            observation_key = (
                group_key,
                observation["reporting_week_start"],
            )

            # Historical observations are used for baselines only.
            if observation_key not in requested_week_keys:
                continue

            baseline_evidence = group_observations[
                max(0, index - filters.lookback_periods):index
            ]

            limitations = [MISSING_DATE_LIMITATION]

            baseline_available = (
                len(baseline_evidence) >= filters.minimum_baseline_periods
            )

            if not baseline_available:
                limitations.append(
                    "Insufficient prior reporting weeks for the configured "
                    f"minimum of {filters.minimum_baseline_periods}."
                )

                baseline_cases = None
                baseline_deaths = None
                case_change = None
                case_percentage_change = None

            else:
                baseline_cases = mean(
                    item["observed_cases"]
                    for item in baseline_evidence
                )

                baseline_deaths = mean(
                    item["observed_deaths"]
                    for item in baseline_evidence
                )

                case_change = (
                    observation["observed_cases"] - baseline_cases
                )

                case_percentage_change = (
                    None
                    if baseline_cases == 0
                    else (case_change / baseline_cases) * 100
                )

                if baseline_cases == 0:
                    limitations.append(
                        "Case percentage change is undefined because the "
                        "historical baseline is zero."
                    )

            trend_points.append({
                **observation,
                "baseline_cases": baseline_cases,
                "baseline_deaths": baseline_deaths,
                "case_change": case_change,
                "case_percentage_change": case_percentage_change,
                "baseline_available": baseline_available,
                "baseline_evidence": [
                    {
                        "reporting_week": item["reporting_week"],
                        "cases": item["observed_cases"],
                        "deaths": item["observed_deaths"],
                    }
                    for item in baseline_evidence
                ],
                "limitations": limitations,
            })

    return trend_points
