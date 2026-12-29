FROM python:3.12-slim AS blog

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

# Set to requirements-chat.txt to include the optional chat assistant.
ARG REQUIREMENTS=requirements.txt
COPY requirements*.txt ./
RUN pip install --no-cache-dir -r ${REQUIREMENTS}

COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app

RUN useradd --create-home --uid 1000 blog && mkdir media && chown blog:blog media
USER blog

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

# Adds the tests. Used only by the "tests" service in docker-compose.yaml.
FROM blog AS tests
USER root
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY pytest.ini ./
COPY tests ./tests
USER blog
CMD ["pytest", "-p", "no:cacheprovider"]
