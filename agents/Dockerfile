# Smart Hospital agents image. AGENT_ROLE = orchestrator | mcp | all | <agent name>
FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/app/.data AGENT_ROLE=all
WORKDIR /app
COPY requirements.txt requirements-agents.txt ./
RUN pip install --no-cache-dir -r requirements-agents.txt && useradd --uid 10001 --no-create-home app \
 && mkdir -p /app/.data && chown 10001:10001 /app/.data
COPY common/ common/
COPY data/ data/
COPY agents/ agents/
COPY services/__init__.py services/
STOPSIGNAL SIGTERM
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=60s CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:8000/health')"
CMD ["sh", "-c", "case \"$AGENT_ROLE\" in orchestrator) m=agents.orchestrator.app:app;; mcp) m=agents.mcp_servers.server:app;; *) m=agents.runtime:app;; esac; exec uvicorn $m --host 0.0.0.0 --port 8000 --timeout-graceful-shutdown 20"]
