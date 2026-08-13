"""Load ingestion-service modules without conflicting with chatbot-service."""

from __future__ import annotations

import sys
from pathlib import Path

INGESTION_ROOT = Path(__file__).resolve().parents[1] / "ingestion-service"
INGESTION_PATH = str(INGESTION_ROOT)

if INGESTION_PATH not in sys.path:
    sys.path.insert(0, INGESTION_PATH)

from consumer.stream_consumer import StreamConsumer  # noqa: E402
from models.db_models import FailedEvent, InferenceLog, Message  # noqa: E402
from pii.redactor import redact_pii  # noqa: E402
from database import Base  # noqa: E402
