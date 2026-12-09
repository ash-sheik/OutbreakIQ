from datetime import date
from fastapi.testclient import TestClient
from app.main import app

from unittest.mock import patch
from mysql.connector import IntegrityError

client = TestClient(app)


def test_health_check():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy",
        "service": "OutbreakIQ API"
    }

def test_negative_cases_rejected():
    outbreak_data = {
        "unique_id": "TEST/NEGATIVE/001",
        "state": "Kerala",
        "district": "Kasaragod",
        "disease": "Dengue",
        "cases": -10,
        "deaths": 0,
        "outbreak_start_date": "2024-08-01",
        "reporting_date": "2024-08-03",
        "status": "Under Control",
        "comments": "Automated validation test"
    }

    response = client.post("/outbreaks", json=outbreak_data)

    assert response.status_code == 422

def test_deaths_exceed_cases_rejected():
    outbreak_data = {
        "unique_id": "TEST/DEATHS/001",
        "state": "Kerala",
        "district": "Kasaragod",
        "disease": "Dengue",
        "cases": 10,
        "deaths": 15,
        "outbreak_start_date": "2024-08-01",
        "reporting_date": "2024-08-03",
        "status": "Under Control",
        "comments": "Automated validation test"
    }

    response = client.post("/outbreaks", json=outbreak_data)

    assert response.status_code == 422
    assert "Number of deaths cannot exceed number of cases" in response.text

def test_invalid_reporting_date_rejected():
    outbreak_data = {
        "unique_id": "TEST/DATE/001",
        "state": "Kerala",
        "district": "Kasaragod",
        "disease": "Dengue",
        "cases": 20,
        "deaths": 0,
        "outbreak_start_date": "2024-08-10",
        "reporting_date": "2024-08-05",
        "status": "Under Control",
        "comments": "Automated date validation test"
    }

    response = client.post("/outbreaks", json=outbreak_data)

    assert response.status_code == 422
    assert "Reporting date cannot be earlier than outbreak start date" in response.text

def test_duplicate_outbreak_rejected():
    outbreak_data = {
        "unique_id": "TEST/DUPLICATE/001",
        "state": "Kerala",
        "district": "Kasaragod",
        "disease": "Dengue",
        "cases": 20,
        "deaths": 0,
        "outbreak_start_date": "2024-08-01",
        "reporting_date": "2024-08-03",
        "status": "Under Control",
        "comments": "Automated duplicate ID test"
    }

    duplicate_error = IntegrityError(
        msg="Duplicate entry for primary key",
        errno=1062
    )

    with patch(
        "app.main.save_outbreak",
        side_effect=duplicate_error
    ):
        response = client.post(
            "/outbreaks",
            json=outbreak_data
        )

    assert response.status_code == 409
    assert response.json() == {
        "detail": "Outbreak ID already exists"
    }

def test_create_outbreak_success():
    outbreak_data = {
        "unique_id": "TEST/SUCCESS/001",
        "state": "Kerala",
        "district": "Kasaragod",
        "disease": "Dengue",
        "cases": 25,
        "deaths": 0,
        "outbreak_start_date": "2024-08-01",
        "reporting_date": "2024-08-03",
        "status": "Under Control",
        "comments": "Automated successful creation test"
    }

    with patch(
        "app.main.save_outbreak",
        return_value="TEST/SUCCESS/001"
    ) as mock_save:
        response = client.post(
            "/outbreaks",
            json=outbreak_data
        )

    assert response.status_code == 201
    assert response.json()["message"] == "Outbreak saved successfully"
    assert response.json()["unique_id"] == "TEST/SUCCESS/001"
    assert response.json()["outbreak"] == outbreak_data
    mock_save.assert_called_once()


def test_get_all_outbreaks_success():
    mock_outbreaks = [
        {
            "unique_id": "TEST/001",
            "state": "Kerala",
            "district": "Kasaragod",
            "disease": "Dengue",
            "cases": 25,
            "deaths": 0,
            "outbreak_start_date": "2024-08-01",
            "reporting_date": "2024-08-03",
            "status": "Under Control",
            "comments": "Test record"
        }
    ]

    with patch(
        "app.main.get_filtered_outbreaks",
        return_value=(mock_outbreaks, 1),
    ) as mock_get:
        response = client.get("/outbreaks")

    assert response.status_code == 200

    data = response.json()

    assert data["total_records"] == 1
    assert data["outbreaks"] == mock_outbreaks
    assert data["limit"] == 100
    assert data["offset"] == 0

    mock_get.assert_called_once_with(
        disease=None,
        state=None,
        district=None,
        date_from=None,
        date_to=None,
        limit=100,
        offset=0,
    )


def test_get_outbreak_by_id_success():
    mock_outbreak = {
        "unique_id": "KL/KSD/2024/002",
        "state": "Kerala",
        "district": "Kasaragod",
        "disease": "Dengue",
        "cases": 35,
        "deaths": 0,
        "outbreak_start_date": "2024-08-01",
        "reporting_date": "2024-08-03",
        "status": "Under Control",
        "comments": "Automated retrieval test"
    }

    with patch(
        "app.main.get_outbreak_by_id",
        return_value=mock_outbreak
    ) as mock_get:
        response = client.get(
            "/outbreaks/KL/KSD/2024/002"
        )

    assert response.status_code == 200
    assert response.json() == mock_outbreak

    mock_get.assert_called_once_with(
        "KL/KSD/2024/002"
    )

def test_get_outbreak_by_id_not_found():
    with patch(
        "app.main.get_outbreak_by_id",
        return_value=None
    ) as mock_get:
        response = client.get(
            "/outbreaks/TEST/NOTFOUND/999"
        )

    assert response.status_code == 404

    assert response.json() == {
        "detail": "Outbreak not found"
    }

    mock_get.assert_called_once_with(
        "TEST/NOTFOUND/999"
    )


def test_run_analysis_success():
    mock_result = {
        "rule_id": "case_increase_v1",
        "rule_version": 1,
        "trend_points_evaluated": 10,
        "alerts_found": 1,
        "alerts": [{"alert_id": 42}],
        "message": (
            "Alerts are analytical findings requiring verification; "
            "they do not confirm an outbreak."
        ),
    }

    with patch(
        "app.main.run_anomaly_analysis",
        return_value=mock_result,
    ) as mock_run:
        response = client.post(
            "/analysis/run",
            json={"minimum_baseline_periods": 4},
        )

    assert response.status_code == 200
    assert response.json() == mock_result
    mock_run.assert_called_once()


def test_run_analysis_rejects_negative_threshold():
    response = client.post(
        "/analysis/run?percentage_change_threshold=-1",
        json={"minimum_baseline_periods": 4},
    )

    assert response.status_code == 422


def test_list_alerts_success():
    mock_alerts = [
        {"alert_id": 42, "disease": "Dengue", "state": "Kerala"}
    ]

    with patch(
        "app.main.list_alerts",
        return_value=mock_alerts,
    ) as mock_list:
        response = client.get(
            "/alerts",
            params={
                "disease": "Dengue",
                "state": "Kerala",
                "limit": 20,
                "offset": 5,
            },
        )

    assert response.status_code == 200
    assert response.json()["alerts"] == mock_alerts
    assert response.json()["limit"] == 20
    assert response.json()["offset"] == 5
    mock_list.assert_called_once_with(
        disease="Dengue",
        state="Kerala",
        limit=20,
        offset=5,
    )


def test_list_alerts_rejects_invalid_pagination():
    response = client.get("/alerts?limit=0")

    assert response.status_code == 422


def test_get_alert_success():
    mock_alert = {
        "alert_id": 42,
        "disease": "Dengue",
        "evidence": [{"evidence_id": 1}],
    }

    with patch(
        "app.main.get_alert_by_id",
        return_value=mock_alert,
    ) as mock_get:
        response = client.get("/alerts/42")

    assert response.status_code == 200
    assert response.json() == mock_alert
    mock_get.assert_called_once_with(42)


def test_get_alert_not_found():
    with patch(
        "app.main.get_alert_by_id",
        return_value=None,
    ) as mock_get:
        response = client.get("/alerts/999")

    assert response.status_code == 404
    assert response.json() == {"detail": "Alert not found"}
    mock_get.assert_called_once_with(999)


def test_get_alert_rejects_non_positive_id():
    response = client.get("/alerts/0")

    assert response.status_code == 422


def test_get_trends_success():
    mock_points = [
        {
            "disease": "Dengue",
            "state": "Kerala",
            "district": "Kasaragod",
            "reporting_week": "2025-W48",
            "reporting_week_start": "2025-11-24",
            "observed_cases": 100,
            "observed_deaths": 2,
            "baseline_cases": 50,
            "baseline_deaths": 1,
            "case_change": 50,
            "case_percentage_change": 100.0,
            "baseline_available": True,
            "baseline_evidence": [],
            "limitations": [],
        }
    ]

    with patch(
        "app.main.calculate_trends",
        return_value=mock_points,
    ) as mock_calculate:
        response = client.get(
            "/analytics/trends"
            "?disease=Dengue"
            "&state=Kerala"
            "&date_from=2025-11-01"
            "&date_to=2025-12-31"
        )

    assert response.status_code == 200

    data = response.json()

    assert data["total_points"] == 1
    assert data["points"] == mock_points
    assert data["filters"]["disease"] == "Dengue"
    assert data["filters"]["state"] == "Kerala"
    assert data["filters"]["date_from"] == "2025-11-01"
    assert data["filters"]["date_to"] == "2025-12-31"

    mock_calculate.assert_called_once()


def test_get_trends_rejects_invalid_date_range():
    with patch("app.main.calculate_trends") as mock_calculate:
        response = client.get(
            "/analytics/trends"
            "?date_from=2025-12-31"
            "&date_to=2025-12-01"
        )

    assert response.status_code == 422
    assert "date_from must be earlier" in response.text

    mock_calculate.assert_not_called()


def test_get_trends_rejects_invalid_baseline_configuration():
    with patch("app.main.calculate_trends") as mock_calculate:
        response = client.get(
            "/analytics/trends"
            "?lookback_periods=4"
            "&minimum_baseline_periods=8"
        )

    assert response.status_code == 422
    assert "minimum_baseline_periods cannot exceed" in response.text

    mock_calculate.assert_not_called()


def test_get_outbreaks_with_filters_and_pagination():
    mock_outbreaks = [
        {
            "record_id": 25,
            "unique_id": "TEST/025",
            "disease": "Dengue",
            "state": "Kerala",
            "district": "Kasaragod",
            "cases": 25,
            "deaths": 0,
            "outbreak_start_date": "2026-01-08",
            "reporting_date": "2026-01-10",
            "status": "Under Control",
        }
    ]

    with patch(
        "app.main.get_filtered_outbreaks",
        return_value=(mock_outbreaks, 45),
    ) as mock_get:
        response = client.get(
            "/outbreaks"
            "?disease=Dengue"
            "&state=Kerala"
            "&district=Kasaragod"
            "&date_from=2026-01-01"
            "&date_to=2026-01-31"
            "&limit=10"
            "&offset=20"
        )

    assert response.status_code == 200

    data = response.json()

    assert data["total_records"] == 45
    assert data["outbreaks"] == mock_outbreaks
    assert data["limit"] == 10
    assert data["offset"] == 20

    mock_get.assert_called_once_with(
        disease="Dengue",
        state="Kerala",
        district="Kasaragod",
        date_from=date(2026, 1, 1),
        date_to=date(2026, 1, 31),
        limit=10,
        offset=20,
    )


def test_get_outbreaks_rejects_invalid_date_range():
    with patch("app.main.get_filtered_outbreaks") as mock_get:
        response = client.get(
            "/outbreaks"
            "?date_from=2026-02-01"
            "&date_to=2026-01-01"
        )

    assert response.status_code == 422
    assert "date_from must be earlier" in response.text

    mock_get.assert_not_called()


def test_get_outbreaks_rejects_invalid_limit():
    with patch("app.main.get_filtered_outbreaks") as mock_get:
        response = client.get("/outbreaks?limit=501")

    assert response.status_code == 422
    mock_get.assert_not_called()


def test_get_outbreaks_rejects_negative_offset():
    with patch("app.main.get_filtered_outbreaks") as mock_get:
        response = client.get("/outbreaks?offset=-1")

    assert response.status_code == 422
    mock_get.assert_not_called()
