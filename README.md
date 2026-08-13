# LLM Inference Logging & Ingestion System

Production-grade reference implementation: chatbot → auto-instrumented SDK → async ingestion → Postgres → dashboards.

## Quick Start

```bash
cp .env.example .env
# Add your provider API key(s) to .env

docker compose up --build
```

| Service | URL |
|---------|-----|
| Chat UI | http://localhost:5000 |
| Ingestion metrics | http://localhost:5001/metrics |
| Prometheus | http://localhost:9090 |
| Grafana | http://localhost:3000 (admin/admin) |

## Architecture

```
┌─────────────┐     SSE      ┌──────────────────┐
│   Browser   │◄────────────►│ chatbot-service  │
└─────────────┘              │  + llm_logger    │
                             └────────┬─────────┘
                                      │ XADD (async, non-blocking)
                                      ▼
                             ┌──────────────────┐
                             │   Redis Stream   │
                             └────────┬─────────┘
                                      │ XREADGROUP
                                      ▼
                             ┌──────────────────┐
                             │ ingestion-service│──► /metrics
                             │  PII redaction   │
                             └────────┬─────────┘
                                      │
                                      ▼
                             ┌──────────────────┐
                             │    PostgreSQL    │
                             └──────────────────┘
```

## Project Layout

```
chatbot-service/     Flask chat API + static UI
ingestion-service/   Stream consumer, PII, metrics, Alembic migrations
llm_logger/          Installable SDK (decorator + context manager)
k8s/                 Kubernetes manifests (Deployments, HPA, Ingress)
prometheus/          Scrape config
grafana/             Pre-built dashboard JSON
tests/               Unit + integration tests
```

## Schema Design

### Why `inference_logs` is separate from `messages`

A single user turn can trigger **multiple provider calls**: retries after transient errors, tool/function invocations, reranking steps, or fallback to a secondary model. `messages` stores the conversational transcript (what the user saw); `inference_logs` stores **one row per provider invocation** with latency, TTFT, token counts, and status. This keeps analytics accurate without duplicating or splitting message content.

### Raw vs redacted content

| Column | Purpose |
|--------|---------|
| `messages.content` | Full raw text from chatbot-service (debugging, authorized access) |
| `messages.redacted_content` | PII-scrubbed copy for safer display/export |
| `inference_logs.*_preview` | Redacted short previews for dashboards |

**Tradeoff:** We store raw content in `messages.content` because debugging production LLM issues often requires seeing exact inputs. PII redaction runs in `ingestion-service` before previews and `redacted_content` are written. In a stricter compliance environment, you'd encrypt raw content at rest or omit it entirely — documented here as a conscious choice, not an oversight.

## Tradeoffs

| Decision | Choice | Why |
|----------|--------|-----|
| Message queue | Redis Streams | Simpler ops than Kafka for this scale; consumer groups + at-least-once delivery; already in compose stack |
| Disk fallback | SQLite WAL | Durable, single-file, no extra dependencies; good enough for burst Redis outages |
| Frontend | Vanilla JS (not React build chain) | Zero Node build step in Docker; SSE streaming is straightforward with fetch + ReadableStream. React would add DX benefits but cost compose complexity — acceptable shortcut for a reference impl |
| Provider config | Runtime env var | `LLM_PROVIDER=openai\|anthropic\|gemini` — no code changes to switch |
| Chat DB writes | chatbot-service owns conversations | Low-latency UX; ingestion enriches analytics copy asynchronously |
| Idempotency | Best-effort | Duplicate stream entries could create duplicate inference_logs; production would dedupe on `event_id` |

## SDK Usage

```python
from llm_logger import LLMLogger, log_inference, inference_context

logger = LLMLogger(redis_url="redis://localhost:6379/0")
logger.start_retry_worker()

# Decorator
@log_inference(logger, conversation_id="...", provider="openai", model="gpt-4o-mini")
def call_llm(...):
    ...

# Context manager
with inference_context(logger, conversation_id="...", provider="openai", model="gpt-4o-mini") as ctx:
    for chunk in stream:
        ctx.record_first_token()
    ctx.set_result(full_text, input_tokens=10, output_tokens=20)
```

If Redis is down, events append to a local SQLite queue and a background thread retries with exponential backoff. **Never raises, never blocks the chat response.**

## Running Tests

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e llm_logger -r requirements-dev.txt -r chatbot-service/requirements.txt -r ingestion-service/requirements.txt
pytest tests/ -m "not integration"
pytest tests/test_integration.py -m integration  # requires Docker
```

## Kubernetes

Manifests under `k8s/` include Deployments, Services, HPA, ConfigMap, Secret, and Ingress routing:

- `/chat` → chatbot-service
- `/ingest`, `/metrics` → ingestion-service

Apply with your registry images substituted:

```bash
kubectl apply -f k8s/configmap-secret.yaml
kubectl apply -f k8s/chatbot-deployment.yaml
kubectl apply -f k8s/ingestion-deployment.yaml
kubectl apply -f k8s/ingress.yaml
```

## What I'd Improve With More Time

- Dedup ingestion on `event_id` (unique index + upsert)
- Encrypt `messages.content` at rest with KMS
- OpenTelemetry traces linking chat request → stream entry → DB row
- Separate read replica for analytics queries
- Helm chart with values for all environments
- AuthN/AuthZ on raw content access path
