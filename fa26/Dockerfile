FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOST=0.0.0.0 PORT=8080
WORKDIR /app/fa26
COPY web/requirements-deploy.txt web/requirements-deploy.txt
RUN pip install --no-cache-dir -r web/requirements-deploy.txt
COPY src src
COPY retrieval retrieval
# the pinned dataset: CSVs plus manifest.json (src/dataset.py); the graph in Neo4j must hold the same snapshot
COPY benchmark/snapshot benchmark/snapshot
COPY kb kb
COPY scripts/build_dataset.py scripts/build_dataset.py
# kb_search index: built from the pinned dataset at image build time (stdlib only: csv + sqlite3 FTS5); kb_meta
# records the dataset's snapshot_id, which the adapter's guard checks at run time.
ENV IATI_KB_PATH=/app/fa26/data/kb/kb_snapshot.sqlite
RUN python scripts/build_dataset.py build --no-suggestions
COPY web web
# deploy gate: the pinned dataset verifies, and the KB and the suggestions shipped in the image were built from it
RUN python scripts/build_dataset.py check --strict
RUN useradd --create-home atlas && chown -R atlas /app
USER atlas
EXPOSE 8080
CMD ["python", "web/server.py"]
