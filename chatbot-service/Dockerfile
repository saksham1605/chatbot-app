FROM python:3.11-slim

WORKDIR /app

COPY llm_logger/ /app/llm_logger/
COPY chatbot-service/requirements.txt /app/chatbot-service/requirements.txt

RUN pip install --no-cache-dir -e /app/llm_logger \
    && pip install --no-cache-dir -r /app/chatbot-service/requirements.txt

COPY chatbot-service/ /app/chatbot-service/

ENV PYTHONPATH=/app/chatbot-service
WORKDIR /app/chatbot-service

EXPOSE 5000

CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "2", "--threads", "4", "app:create_app()"]
