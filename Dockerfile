FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8000

WORKDIR /app

RUN pip install --no-cache-dir boto3>=1.34.0 && \
    useradd --create-home --shell /bin/bash appuser

COPY lambda_handler.py server.py recovery_model_app.py mcp_server.py ops.py .policy-freeze ./
COPY ledgerconnect ./ledgerconnect
COPY rulebook ./rulebook
COPY ml_brain ./ml_brain
COPY data ./data
COPY web ./web

RUN chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=3s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2)" || exit 1

CMD ["python", "server.py", "--host", "0.0.0.0", "--port", "8000"]
