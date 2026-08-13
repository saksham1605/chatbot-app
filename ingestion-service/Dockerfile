FROM python:3.11-slim

WORKDIR /app

COPY llm_logger/ /app/llm_logger/
COPY ingestion-service/requirements.txt /app/ingestion-service/requirements.txt
RUN pip install --no-cache-dir -e /app/llm_logger \
    && pip install --no-cache-dir -r /app/ingestion-service/requirements.txt

COPY ingestion-service/ /app/ingestion-service/

ENV PYTHONPATH=/app/ingestion-service
WORKDIR /app/ingestion-service

EXPOSE 5001

CMD ["gunicorn", "--bind", "0.0.0.0:5001", "--workers", "1", "--threads", "2", "app:create_app()"]
