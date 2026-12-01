# Penguin ETL pipeline image: Python, the locked dependencies, the code,
# the sample data, and the tests. See README.md for build/run/test commands.
FROM python:3.13-slim

LABEL org.opencontainers.image.title="penguin-etl" \
      org.opencontainers.image.description="ETL pipeline: average Palmer Penguins body mass by species and island" \
      org.opencontainers.image.source="https://github.com/ijgarrett/project-01-penguin-etl" \
      org.opencontainers.image.version="1.0.0" \
      org.opencontainers.image.licenses="MIT"

# A fixed uv version, copied out of the official uv image.
COPY --from=ghcr.io/astral-sh/uv:0.12.18 /uv /bin/uv

RUN useradd --create-home app

WORKDIR /app

# Dependencies first, so code changes do not invalidate this cached layer.
# The dev group (pytest) is included so the tests can run in the container.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project --no-cache

COPY src/ ./src/
COPY tests/ ./tests/
COPY data/ ./data/
COPY expected_output/ ./expected_output/

# /app/output is the mount point for the host output directory. Owning it as
# app lets the pipeline also write here when no directory is mounted.
RUN mkdir -p /app/output && chown app:app /app/output

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONPATH=/app/src \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

USER app

ENTRYPOINT ["python", "-m", "penguin_etl.pipeline"]
CMD ["--input", "data/penguins.csv", "--output-dir", "output"]
