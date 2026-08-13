"""Prometheus metrics for ingestion-service."""

from __future__ import annotations

from prometheus_client import Counter, Histogram

INGESTION_LATENCY = Histogram(
    "ingestion_request_latency_seconds",
    "Latency of ingestion event processing",
    ["provider", "model"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)

TOKEN_THROUGHPUT = Counter(
    "ingestion_tokens_total",
    "Total tokens ingested",
    ["provider", "model", "direction"],
)

INGESTION_ERRORS = Counter(
    "ingestion_errors_total",
    "Ingestion errors by provider/model/status",
    ["provider", "model", "status"],
)

VALIDATION_FAILURES = Counter(
    "ingestion_validation_failures_total",
    "Events that failed Pydantic validation",
)
