"""
Portfolio Insights — endpoint benchmark.

Benchmarks all 7 dashboard endpoints against the load-test tenant
(seeded by scripts/seed_load_test.py).  Uses httpx's ASGITransport so no
running HTTP server is required.

Usage:
  DATABASE_URL=... uv run python scripts/benchmark_endpoints.py
  DATABASE_URL=... uv run python scripts/benchmark_endpoints.py --requests 100

Target: p95 < 300 ms for every endpoint.

Output example:
  endpoint                              n     p50     p95     p99     max  PASS
  GET /portfolio-insights/concentration 50   18ms    42ms    61ms    80ms   OK
  ...
"""

import argparse
import asyncio
import os
import statistics
import sys
import time

import httpx

# ── prerequisites check ───────────────────────────────────────────────────────
# These imports require the app to be importable (run from backend/ directory
# with uv run, i.e. PYTHONPATH set correctly).
try:
    from app.core.security import create_access_token
    from app.main import create_app
except ImportError as exc:
    print(f"ERROR: Cannot import app — run from backend/ with 'uv run': {exc}")
    sys.exit(1)

# ── load-test tenant constants (must match seed_load_test.py) ─────────────────
def _ld(domain: int, seq: int) -> str:
    return f"1d{domain:06d}-0000-0000-0000-{seq:012d}"

LOAD_T    = _ld(0, 1)
LOAD_USER = _ld(0, 2)

P95_TARGET_MS = 300

# ── Endpoints to benchmark ───────────────────────────────────────────────────
ENDPOINTS = [
    ("GET /portfolio-insights/concentration",        "/portfolio-insights/concentration"),
    ("GET /portfolio-insights/risk-distribution",    "/portfolio-insights/risk-distribution"),
    ("GET /portfolio-insights/risk-distribution/detail", "/portfolio-insights/risk-distribution/detail"),
    ("GET /portfolio-insights/dependency-matrix",    "/portfolio-insights/dependency-matrix"),
    ("GET /portfolio-insights/clusters (segment)",   "/portfolio-insights/clusters?grouping=segment"),
    ("GET /portfolio-insights/clusters (sector)",    "/portfolio-insights/clusters?grouping=market_sector"),
    ("GET /portfolio-insights/insights",             "/portfolio-insights/insights"),
]


# ── Benchmark runner ──────────────────────────────────────────────────────────

async def _run_benchmark(n: int) -> list[dict]:
    app = create_app()
    token = create_access_token(
        user_id=LOAD_USER,
        tenant_id=LOAD_T,
        role_name="TENANT_ADMIN",
        email="lt-admin@loadtest.internal",
    )
    headers = {"Authorization": f"Bearer {token}"}

    results = []

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
        headers=headers,
        timeout=30.0,
    ) as client:
        # Warm-up: one request per endpoint (not counted in stats)
        for _, path in ENDPOINTS:
            try:
                await client.get(path)
            except Exception:
                pass

        for label, path in ENDPOINTS:
            latencies_ms = []
            errors = 0
            for _ in range(n):
                t0 = time.perf_counter()
                try:
                    resp = await client.get(path)
                    if resp.status_code not in (200, 201):
                        errors += 1
                except Exception:
                    errors += 1
                    continue
                latencies_ms.append((time.perf_counter() - t0) * 1000)

            if not latencies_ms:
                results.append({
                    "label": label, "n": n, "errors": errors,
                    "p50": None, "p95": None, "p99": None, "max": None,
                })
                continue

            sorted_lat = sorted(latencies_ms)
            p50 = statistics.median(sorted_lat)
            p95 = sorted_lat[int(len(sorted_lat) * 0.95)]
            p99 = sorted_lat[int(len(sorted_lat) * 0.99)]
            results.append({
                "label": label, "n": len(latencies_ms), "errors": errors,
                "p50": p50, "p95": p95, "p99": p99, "max": sorted_lat[-1],
            })

    return results


def _print_results(results: list[dict]) -> bool:
    col_w = max(len(r["label"]) for r in results) + 2
    header = (
        f"{'endpoint':<{col_w}}  {'n':>5}  {'p50':>7}  {'p95':>7}  "
        f"{'p99':>7}  {'max':>7}  status"
    )
    print()
    print(header)
    print("-" * len(header))

    all_pass = True
    for r in results:
        if r["p95"] is None:
            line = (
                f"{r['label']:<{col_w}}  {r['n']:>5}  "
                f"{'ERR':>7}  {'ERR':>7}  {'ERR':>7}  {'ERR':>7}  FAIL (all errors)"
            )
            all_pass = False
        else:
            passed = r["p95"] <= P95_TARGET_MS
            if not passed:
                all_pass = False
            status = "OK" if passed else f"SLOW (p95={r['p95']:.0f}ms > {P95_TARGET_MS}ms)"
            line = (
                f"{r['label']:<{col_w}}  {r['n']:>5}  "
                f"{r['p50']:>6.0f}ms  {r['p95']:>6.0f}ms  "
                f"{r['p99']:>6.0f}ms  {r['max']:>6.0f}ms  {status}"
            )
        print(line)

    print()
    if all_pass:
        print(f"ALL PASS — p95 < {P95_TARGET_MS}ms on all endpoints.")
    else:
        print(f"SOME ENDPOINTS EXCEED TARGET (p95 < {P95_TARGET_MS}ms).")
    return all_pass


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark portfolio-insights endpoints")
    parser.add_argument("--requests", type=int, default=50,
                        help="Requests per endpoint (default: 50)")
    args = parser.parse_args()

    print(f"Benchmarking {len(ENDPOINTS)} endpoints × {args.requests} requests each")
    print(f"Tenant: LOADTEST ({LOAD_T})")
    print(f"Target: p95 < {P95_TARGET_MS}ms\n")

    results = asyncio.run(_run_benchmark(args.requests))
    passed = _print_results(results)
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
