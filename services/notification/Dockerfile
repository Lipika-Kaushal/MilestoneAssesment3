# Smart Hospital - notification-service (build context: repository root)
FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/app/.data SERVICE_NAME=notification-service OTEL_SERVICE_NAME=notification-service
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --no-create-home app \
 && mkdir -p /app/.data && chown 10001:10001 /app/.data
COPY common/ common/
COPY data/__init__.py data/synthetic.py data/
COPY services/__init__.py services/
COPY services/notification/ services/notification/

STOPSIGNAL SIGTERM
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=60s CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:8000/health')"
CMD ["uvicorn", "services.notification.app.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "20", "--proxy-headers", "--forwarded-allow-ips", "*"]
