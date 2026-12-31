FROM python:3.12-slim AS blog

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

# Set to ".[chat]" to include the optional chat assistant.
ARG INSTALL_TARGET=.
COPY pyproject.toml ./
RUN pip install --no-cache-dir "${INSTALL_TARGET}"

COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app

RUN useradd --create-home --uid 1000 blog && mkdir media && chown blog:blog media
USER blog

# Uvicorn reads its address from UVICORN_HOST and UVICORN_PORT. docker-compose.yml sets both.
CMD ["uvicorn", "app.main:app", "--no-access-log"]

# Adds the tests. Used only by the "tests" service in docker-compose.yml.
FROM blog AS tests
USER root
RUN pip install --no-cache-dir ".[dev]"
COPY tests ./tests
USER blog
CMD ["pytest", "-p", "no:cacheprovider"]
