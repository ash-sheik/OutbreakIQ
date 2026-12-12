"""Performance regression tests for OutbreakIQ API."""

import time
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


class TestPerformance:
    """Performance benchmarks for critical API endpoints."""

    def test_health_check_performance(self):
        """Health check should respond in < 100ms."""
        with patch("app.main.check_database_connection") as mock_db:
            mock_db.return_value = {"status": "up", "error": None}

            latencies = []
            for _ in range(100):
                start = time.perf_counter()
                response = client.get("/health")
                latencies.append(time.perf_counter() - start)
                assert response.status_code == 200

            avg_latency = sum(latencies) / len(latencies)
            max_latency = max(latencies)

            assert avg_latency < 0.01, f"Avg latency {avg_latency:.3f}s exceeds 10ms"
            assert max_latency < 0.05, f"Max latency {max_latency:.3f}s exceeds 50ms"

    def test_list_outbreaks_performance(self):
        """List outbreaks should respond in < 100ms for small datasets."""
        with patch(
            "app.main.get_filtered_outbreaks"
        ) as mock_filter:
            # Mock empty result set
            mock_filter.return_value = ([], 0)

            latencies = []
            for _ in range(50):
                start = time.perf_counter()
                response = client.get("/outbreaks?limit=100")
                latencies.append(time.perf_counter() - start)
                assert response.status_code == 200

            avg_latency = sum(latencies) / len(latencies)
            max_latency = max(latencies)

            assert avg_latency < 0.05, f"Avg latency {avg_latency:.3f}s exceeds 50ms"
            assert max_latency < 0.1, f"Max latency {max_latency:.3f}s exceeds 100ms"

    def test_trends_performance(self):
        """Trend analysis should complete in < 200ms."""
        with patch(
            "app.main.calculate_trends"
        ) as mock_trends:
            # Mock trend calculation
            mock_trends.return_value = [
                {
                    "week": f"2024-W{i:02d}",
                    "disease": "Dengue",
                    "cases": 10 + i * 5,
                    "baseline": 8 + i * 4,
                    "increase_from_baseline": 25.0,
                }
                for i in range(8)
            ]

            latencies = []
            for _ in range(25):
                start = time.perf_counter()
                response = client.get("/analytics/trends?disease=Dengue&state=Kent")
                latencies.append(time.perf_counter() - start)
                assert response.status_code == 200

            avg_latency = sum(latencies) / len(latencies)
            max_latency = max(latencies)

            assert avg_latency < 0.05, f"Avg latency {avg_latency:.3f}s exceeds 50ms"
            assert max_latency < 0.15, f"Max latency {max_latency:.3f}s exceeds 150ms"

    def test_concurrent_request_handling(self):
        """API should handle concurrent requests without degradation."""
        import threading

        results = []
        errors = []

        def make_request():
            try:
                with patch(
                    "app.main.check_database_connection"
                ) as mock_db:
                    mock_db.return_value = {"status": "up", "error": None}

                    with patch(
                        "app.main.get_filtered_outbreaks"
                    ) as mock_filter:
                        mock_filter.return_value = ([], 0)

                    start = time.perf_counter()
                    response = client.get("/health")
                    duration = time.perf_counter() - start
                    results.append((response.status_code, duration))
            except Exception as e:
                errors.append(str(e))

        # Simulate 10 concurrent requests
        threads = []
        for _ in range(10):
            t = threading.Thread(target=make_request)
            threads.append(t)

        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(errors) == 0, f"Errors during concurrent requests: {errors}"
        assert len(results) == 10, f"Expected 10 results, got {len(results)}"

        latencies = [r[1] for r in results]
        max_latency = max(latencies)

        assert max_latency < 0.5, f"Concurrent max latency {max_latency:.3f}s exceeds 500ms"