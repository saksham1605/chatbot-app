"""Flask application factory for chatbot-service."""

from __future__ import annotations

import os

from dotenv import load_dotenv
from flask import Flask, send_from_directory
from flask_cors import CORS

from config import Config
from database import Base, create_db_engine, create_session_factory
from llm_logger import LLMLogger
from logging_setup import get_logger, setup_logging
from providers.factory import get_provider
from routes.conversations import conversations_bp
from services.stream_registry import StreamRegistry

load_dotenv()


def create_app() -> Flask:
    config = Config.from_env()
    setup_logging(config.log_level)
    log = get_logger("chatbot-service")

    app = Flask(__name__, static_folder="static", static_url_path="")
    CORS(app)

    engine = create_db_engine(config.database_url)
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)

    llm_logger = LLMLogger(
        redis_url=config.redis_url,
        stream_name=config.redis_stream_name,
        queue_path=config.llm_logger_queue_path,
    )
    llm_logger.start_retry_worker()

    try:
        llm_provider = get_provider(config)
    except ValueError as exc:
        log.warning("provider_not_configured", error=str(exc))
        llm_provider = None

    app.extensions["config"] = config
    app.extensions["db_engine"] = engine
    app.extensions["db_session"] = session_factory
    app.extensions["llm_logger"] = llm_logger
    app.extensions["llm_provider"] = llm_provider
    app.extensions["stream_registry"] = StreamRegistry()

    app.register_blueprint(conversations_bp, url_prefix="/api")

    @app.get("/health")
    def health():
        return {"status": "ok", "provider": config.llm_provider}

    @app.route("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    @app.teardown_appcontext
    def shutdown_logger(exception=None):
        pass

    log.info("chatbot_service_started", provider=config.llm_provider)
    return app


if __name__ == "__main__":
    app = create_app()
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=True)
