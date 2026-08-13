"""Flask application factory for ingestion-service."""

from __future__ import annotations

import os
import sys

from dotenv import load_dotenv
from flask import Flask, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

# Allow importing llm_logger models from sibling package in dev
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from alembic import command
from alembic.config import Config as AlembicConfig

from config import Config
from consumer.stream_consumer import StreamConsumer
from database import Base, create_db_engine, create_session_factory
from logging_setup import get_logger, setup_logging

load_dotenv()


def run_migrations(database_url: str) -> None:
    alembic_cfg = AlembicConfig(os.path.join(os.path.dirname(__file__), "alembic.ini"))
    alembic_cfg.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(alembic_cfg, "head")


def create_app() -> Flask:
    config = Config.from_env()
    setup_logging(config.log_level)
    log = get_logger("ingestion-service")

    app = Flask(__name__)

    engine = create_db_engine(config.database_url)
    try:
        run_migrations(config.database_url)
    except Exception as exc:
        log.warning("migration_failed_fallback_create_all", error=str(exc))
        Base.metadata.create_all(engine)

    session_factory = create_session_factory(engine)
    consumer = StreamConsumer(config, session_factory)
    consumer.start()

    app.extensions["config"] = config
    app.extensions["consumer"] = consumer

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/metrics")
    def metrics():
        return Response(generate_latest(), mimetype=CONTENT_TYPE_LATEST)

    log.info("ingestion_service_started")
    return app


if __name__ == "__main__":
    app = create_app()
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5001")), debug=True)
