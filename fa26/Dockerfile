FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOST=0.0.0.0 PORT=8080
WORKDIR /app/fa26
COPY web/requirements-deploy.txt web/requirements-deploy.txt
RUN pip install --no-cache-dir -r web/requirements-deploy.txt
COPY src src
COPY retrieval retrieval
COPY benchmark/snapshot benchmark/snapshot
COPY benchmark/manifest.json benchmark/manifest.json
COPY kb kb
# kb_search index: built from the pinned snapshot at image build time (stdlib only: csv + sqlite3 FTS5).
# Absolute paths, so the adapter's guard (KB source == SNAPSHOT_DIR, same activity count) passes at run time.
RUN python -m kb.build --graph-dir /app/fa26/benchmark/snapshot --out /app/fa26/data/kb/kb_snapshot.sqlite
ENV IATI_KB_PATH=/app/fa26/data/kb/kb_snapshot.sqlite
COPY web web
RUN useradd --create-home atlas && chown -R atlas /app
USER atlas
EXPOSE 8080
CMD ["python", "web/server.py"]
