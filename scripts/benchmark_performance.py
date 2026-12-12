#!/usr/bin/env python3
"""Performance benchmarking for OutbreakIQ API endpoints.

Run with: python scripts/benchmark_performance.py
"""

import asyncio
import statistics
import time
from typing import Callable

import httpx


async def benchmark_endpoint(
    client: httpx.AsyncClient,
    endpoint: str,
    method: str = "GET",
    num_requests: int = 100,
    warmup: int = 5,
) -> dict:
    """Benchmark a single endpoint and return timing statistics."""
    url = f"{client.base_url}{endpoint}"

    # Warmup requests
    for _ in range(warmup):
        try:
            await client.request(method, url)
        except httpx.HTTPStatusError:
            pass

    # Actual benchmark
    latencies = []
    successes = 0

    start_time = time.time()

    for _ in range(num_requests):
        request_start = time.perf_counter()
        try:
            response = await client.request(method, url)
            if response.status_code == 200:
                successes += 1
            latencies.append(time.perf_counter() - request_start)
        except httpx.HTTPStatusError:
            latencies.append(time.perf_counter() - request_start)

    total_time = time.time() - start_time

    return {
        "endpoint": endpoint,
        "method": method,
        "requests": num_requests,
        "warmup": warmup,
        "total_time_s": round(total_time, 3),
        "avg_latency_ms": round(statistics.mean(latencies) * 1000, 2),
        "p50_latency_ms": round(statistics.median(latencies) * 1000, 2),
        "p95_latency_ms": round(sorted(latencies)[int(len(latencies) * 0.95)] * 1000, 2),
        "p99_latency_ms": round(sorted(latencies)[int(len(latencies) * 0.99)] * 1000, 2),
        "min_latency_ms": round(min(latencies) * 1000, 2),
        "max_latency_ms": round(max(latencies) * 1000, 2),
        "success_rate": f"{(successes / num_requests) * 100:.1f}%",
        "requests_per_second": round(num_requests / total_time, 2),
    }


async def run_benchmarks(base_url: str = "http://localhost:8000"):
    """Run comprehensive benchmarks on all API endpoints."""
    endpoints = [
        ("/", "GET", 100),
        ("/health", "GET", 100),
        ("/outbreaks", "GET", 100),
        ("/alerts", "GET", 100),
        ("/analytics/trends", "GET", 100),
        ("/outbreak_records", "GET", 100),
    ]

    async with httpx.AsyncClient(
        base_url=base_url,
        timeout=30.0,
        follow_redirects=True,
    ) as client:
        results = []
        for endpoint, method, num_requests in endpoints:
            print(f"Benchmarking {method} {endpoint}...")
            try:
                result = await benchmark_endpoint(
                    client, endpoint, method, num_requests
                )
                results.append(result)
            except Exception as e:
                print(f"  Error: {e}")

    return results


def print_results(results: list[dict]):
    """Print benchmark results in a formatted table."""
    print("\n" + "=" * 100)
    print("PERFORMANCE BENCHMARK RESULTS")
    print("=" * 100)

    headers = [
        "Endpoint",
        "RPS",
        "Avg (ms)",
        "P50 (ms)",
        "P95 (ms)",
        "P99 (ms)",
        "Success",
    ]

    print(f"{' '.join(f'{h:<15}' for h in headers)}")
    print("-" * 100)

    for r in results:
        print(
            f"{r['endpoint']:<15} "
            f"{r['requests_per_second']:>6} "
            f"{r['avg_latency_ms']:>8.2f} "
            f"{r['p50_latency_ms']:>8.2f} "
            f"{r['p95_latency_ms']:>8.2f} "
            f"{r['p99_latency_ms']:>8.2f} "
            f"{r['success_rate']:>10}"
        )

    print("=" * 100)


if __name__ == "__main__":
    import sys

    print("Starting OutbreakIQ performance benchmarks...")
    print("Ensure the API server is running at http://localhost:8000")

    base_url = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"

    try:
        results = asyncio.run(run_benchmarks(base_url))
        if results:
            print_results(results)
        else:
            print("No successful benchmarks completed.")
    except Exception as e:
        print(f"Benchmark failed: {e}")