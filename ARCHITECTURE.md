# Architecture

## Ingestion Flow

1. **Chat request** hits `chatbot-service`. User message is persisted synchronously for UX.
2. **LLM call** runs (streaming or sync). The `llm_logger` SDK wraps the call.
3. **On completion** (stream close, error, or cancel), SDK builds an `InferenceLogEvent` and calls `publish()`.
4. **Publish path:**
   - Try `XADD` to Redis Stream (2s socket timeout, non-blocking caller thread).
   - On failure → append to SQLite WAL queue on disk.
   - Background retry thread drains queue with exponential backoff (cap 300s).
5. **ingestion-service** consumer reads via `XREADGROUP`, validates with Pydantic.
6. **Invalid events** → `failed_events` dead-letter table (nothing silently dropped).
7. **Valid events** → PII redaction on previews/redacted columns → Postgres writes → `XACK`.

## Logging Strategy

Both services use **structured JSON logging** via `structlog`:

```json
{"event": "chatbot_service_started", "provider": "openai", "level": "info", "timestamp": "..."}
```

- Chat path logs conversation lifecycle events.
- Ingestion logs validation failures, consumer errors, and processing latency.
- SDK uses stdlib logging for fallback/retry events (keeps SDK dependency-light).

## Scaling Considerations

### What breaks first under load

| Bottleneck | Symptom | Mitigation |
|------------|---------|------------|
| LLM provider rate limits | 429 errors, rising latency | Provider-side queuing, backoff, multi-provider fallback |
| Redis Stream memory | OOM on Redis | `MAXLEN ~` on XADD (approximate trim, configured in SDK) |
| Single ingestion consumer thread | Lag between chat and dashboard | Scale ingestion replicas (same consumer group) |
| Postgres write throughput | Ingestion latency histogram grows | Batch inserts, connection pooling, read replicas |
| chatbot gunicorn workers | SSE connection exhaustion | Increase workers/threads, separate streaming tier |

### Failure Handling Assumptions

- **Redis unavailable at publish time:** Disk queue holds events; chat unaffected.
- **Redis unavailable at consume time:** Consumer retries XREADGROUP; messages stay in pending until recovery.
- **Postgres down:** Consumer logs error, does not ACK — message redelivered after restart.
- **Duplicate delivery:** Possible without idempotency key; acceptable for reference impl.
- **PII regex false negatives:** Regex is best-effort; production would add NER/ML classifiers.

## Service Boundaries

```
chatbot-service          ingestion-service
─────────────────        ─────────────────
- User-facing API        - No user-facing chat
- SSE streaming          - Stream consumer only
- Conversation CRUD      - PII redaction
- LLM provider calls     - Analytics persistence
- SDK publish (async)    - Prometheus /metrics
- Own Dockerfile         - Alembic migrations
```

Shared Postgres schema is intentional: chatbot writes conversation UX data; ingestion writes/enriches analytics and redacted copies. In a larger system you'd consider event sourcing or CQRS — here the shared DB simplifies the reference impl.

## Observability

Prometheus scrapes `ingestion-service:5001/metrics`:

- `ingestion_request_latency_seconds` — histogram by provider/model
- `ingestion_tokens_total` — counter by direction (input/output)
- `ingestion_errors_total` — counter with status label
- `ingestion_validation_failures_total` — dead-letter rate

Grafana dashboard `LLM Ingestion Overview` is provisioned from `grafana/dashboards/llm-ingestion.json`.

## Security Notes

- API keys in K8s Secret / `.env` (never committed)
- Raw message content stored for debugging; redacted columns for safer surfaces
- No authentication on API endpoints — add before production deployment
- Ingress assumes internal/trusted network
