import argparse
import copy
import json
import math
import platform
import statistics
import tracemalloc

from concurrent.futures import ThreadPoolExecutor
from time import perf_counter

from contractchain_openapi import (
    validate_openapi,
    canonicalize,
    sha256_digest,
    digest_to_hex,
)

from backend.app.schemas.compatibility import (
    ReportIdentity,
    SpecificationIdentity,
)

from backend.app.services.compatibility import (
    CompatibilityChecker,
    serialize_report,
)

from backend.app.services.compatibility.strategies import (
    BackwardCompatibilityStrategy,
    StrictCompatibilityStrategy,
)


SIZES = (10, 25, 50)
WORKERS = 5
RUNS = 100
WARMUP = 5


def generate_specification(operations):

    paths = {}

    for index in range(operations):

        paths[f"/resource-{index}"] = {
            "post": {
                "operationId": f"createResource{index}",
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "properties": {
                                    "id": {
                                        "type": "integer",
                                    },
                                    "quantity": {
                                        "type": "number",
                                    },
                                },
                                "required": ["id"],
                                "additionalProperties": False,
                            },
                        },
                    },
                },
                "responses": {
                    "200": {
                        "description": "OK",
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "properties": {
                                        "id": {
                                            "type": "integer",
                                        },
                                        "status": {
                                            "type": "string",
                                            "enum": ["CREATED"],
                                        },
                                    },
                                    "required": ["id"],
                                    "additionalProperties": True,
                                },
                            },
                        },
                    },
                },
            },
        }

    return {
        "openapi": "3.1.0",
        "info": {
            "title": "Benchmark API",
            "version": "1",
        },
        "paths": paths,
    }


def generate_candidate(baseline):

    candidate = copy.deepcopy(baseline)

    candidate["info"]["version"] = "2"

    for index, path in enumerate(
        sorted(candidate["paths"])
    ):

        operation = candidate["paths"][path]["post"]

        request_schema = operation["requestBody"][
            "content"
        ]["application/json"]["schema"]

        response_schema = operation["responses"]["200"][
            "content"
        ]["application/json"]["schema"]

        mode = index % 5

        if mode == 0:

            request_schema["properties"]["quantity"] = {
                "type": "integer",
            }

        elif mode == 1:

            request_schema["properties"]["note"] = {
                "type": "string",
            }

        elif mode == 2:

            response_schema["properties"]["status"][
                "enum"
            ].append("PENDING")

        elif mode == 3:

            response_schema["properties"]["message"] = {
                "type": "string",
            }

        else:

            request_schema["properties"]["quantity"][
                "minimum"
            ] = 1

    return candidate


def artifact_identity(document, version):

    return SpecificationIdentity(
        version=version,
        openApiHash=digest_to_hex(
            sha256_digest(
                canonicalize(document)
            )
        ),
    )


def percentile(values, fraction):

    ordered = sorted(values)

    if not ordered:
        return None

    index = max(
        0,
        math.ceil(len(ordered) * fraction) - 1,
    )

    return ordered[index]


def prepare(operations, strategy_name):

    baseline = generate_specification(operations)

    candidate = generate_candidate(baseline)

    validate_openapi(baseline)
    validate_openapi(candidate)

    strict = strategy_name == "Strict"

    arguments = {
        "identity": ReportIdentity(
            reportVersion="1",
            apiId="0x" + "ab" * 32,
        ),
        "baseline": artifact_identity(
            baseline,
            "1",
        ),
        "candidate": artifact_identity(
            candidate,
            "2",
        ),
        "baseline_document": baseline,
        "candidate_document": candidate,
        "policy_version": "2" if strict else "1",
    }

    strategy_class = (
        StrictCompatibilityStrategy
        if strict
        else BackwardCompatibilityStrategy
    )

    return arguments, strategy_class


def execute_analysis(arguments, strategy_class):

    start = perf_counter()

    try:

        checker = CompatibilityChecker(
            strategy_class()
        )

        report = checker.analyze(
            **arguments
        )

        artifact = serialize_report(report)

        elapsed = perf_counter() - start

        return {
            "elapsed": elapsed,
            "digest": artifact.report_hash_hex,
            "changes": report.summary.totalChanges,
            "report_bytes": artifact.size_bytes,
            "error": None,
        }

    except Exception as exc:

        return {
            "elapsed": perf_counter() - start,
            "digest": None,
            "changes": None,
            "report_bytes": None,
            "error": (
                f"{type(exc).__name__}: {exc}"
            ),
        }


def execute_batch(
    arguments,
    strategy_class,
    runs,
    workers,
):

    def run(_):
        return execute_analysis(
            arguments,
            strategy_class,
        )

    with ThreadPoolExecutor(
        max_workers=workers
    ) as executor:

        start = perf_counter()

        results = list(
            executor.map(run, range(runs))
        )

        wall_time = perf_counter() - start

    return results, wall_time


def measure_memory(
    arguments,
    strategy_class,
    workers,
):

    tracemalloc.start()

    try:

        results, _ = execute_batch(
            arguments,
            strategy_class,
            workers,
            workers,
        )

        _, peak = tracemalloc.get_traced_memory()

    finally:

        tracemalloc.stop()

    errors = [
        r["error"]
        for r in results
        if r["error"] is not None
    ]

    return peak, errors


def benchmark(
    operations,
    strategy_name,
    runs=RUNS,
    workers=WORKERS,
):

    arguments, strategy_class = prepare(
        operations,
        strategy_name,
    )

    warmup, _ = execute_batch(
        arguments,
        strategy_class,
        WARMUP,
        workers,
    )

    warmup_errors = [
        r["error"]
        for r in warmup
        if r["error"] is not None
    ]

    if warmup_errors:

        raise RuntimeError(
            f"Warm-up failed: {warmup_errors[0]}"
        )

    results, wall_time = execute_batch(
        arguments,
        strategy_class,
        runs,
        workers,
    )

    completed = [
        r for r in results
        if r["error"] is None
    ]

    errors = [
        r["error"]
        for r in results
        if r["error"] is not None
    ]

    elapsed = [
        r["elapsed"]
        for r in completed
    ]

    digests = {
        r["digest"]
        for r in completed
    }

    peak_memory, memory_errors = measure_memory(
        arguments,
        strategy_class,
        workers,
    )

    within_limit = sum(
        t <= 2.0
        for t in elapsed
    )

    return {
        "operations": operations,
        "strategy": strategy_name,
        "workers": workers,
        "requested": runs,
        "completed": len(completed),
        "errors": len(errors),
        "error_details": sorted(set(errors)),
        "mean_ms": (
            statistics.mean(elapsed) * 1000
            if elapsed else None
        ),
        "median_ms": (
            statistics.median(elapsed) * 1000
            if elapsed else None
        ),
        "p95_ms": (
            percentile(elapsed, 0.95) * 1000
            if elapsed else None
        ),
        "max_ms": (
            max(elapsed) * 1000
            if elapsed else None
        ),
        "throughput_per_second": (
            len(completed) / wall_time
            if wall_time else None
        ),
        "peak_python_memory_mib": (
            peak_memory / 1024**2
        ),
        "memory_errors": memory_errors,
        "within_2s_percent": (
            within_limit / runs * 100
        ),
        "deterministic": (
            len(digests) == 1
            and len(completed) == runs
        ),
        "report_changes": (
            completed[0]["changes"]
            if completed else None
        ),
        "report_size_bytes": (
            completed[0]["report_bytes"]
            if completed else None
        ),
        "baseline_size_bytes": len(
            canonicalize(
                arguments["baseline_document"]
            )
        ),
        "candidate_size_bytes": len(
            canonicalize(
                arguments["candidate_document"]
            )
        ),
        "preliminary_latency_target_met": (
            len(errors) == 0
            and within_limit / runs >= 0.95
        ),
    }


def format_metric(value):

    return (
        f"{value:.2f}"
        if value is not None
        else "N/A"
    )


def print_result(result):

    print(
        f"{result['strategy']:9} | "
        f"{result['operations']:3} ops | "
        f"Mean: {format_metric(result['mean_ms'])} ms | "
        f"P95: {format_metric(result['p95_ms'])} ms | "
        f"Peak: {result['peak_python_memory_mib']:.2f} MiB | "
        f"Within 2s: {result['within_2s_percent']:.1f}% | "
        f"Errors: {result['errors']} | "
        f"Deterministic: {result['deterministic']}"
    )


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--runs",
        type=int,
        default=RUNS,
    )

    parser.add_argument(
        "--workers",
        type=int,
        default=WORKERS,
    )

    parser.add_argument(
        "--output",
        default="compatibility_benchmark.json",
    )

    args = parser.parse_args()

    if args.runs < 1 or args.workers < 1:
        parser.error(
            "runs and workers must be positive"
        )

    results = []

    for operations in SIZES:

        for strategy in ("Backward", "Strict"):

            result = benchmark(
                operations,
                strategy,
                runs=args.runs,
                workers=args.workers,
            )

            results.append(result)

            print_result(result)

    output = {
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "processor": platform.processor(),
        },
        "configuration": {
            "runs": args.runs,
            "workers": args.workers,
            "warmup": WARMUP,
            "includes": [
                "artifact hash verification",
                "structural comparison",
                "reference resolution",
                "technical classification",
                "policy evaluation",
                "report generation",
                "canonicalization and SHA-256",
            ],
            "excludes": [
                "upload parsing",
                "OpenAPI validation",
                "blockchain RPC",
                "REST transport",
                "notarization",
                "persistence",
            ],
        },
        "results": results,
    }

    with open(
        args.output,
        "w",
        encoding="utf-8",
    ) as file:

        json.dump(
            output,
            file,
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        )

    print(f"\nResults saved to {args.output}")

    if any(
        r["errors"]
        or r["memory_errors"]
        or not r["deterministic"]
        for r in results
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
