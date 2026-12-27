# The VocabBot server. Build from the repository root:
#   docker compose -f deploy/compose.yaml up -d --build
FROM python:3.15-slim AS build

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    UV_NO_CACHE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app
RUN pip install uv==0.13.13

WORKDIR /build
COPY pyproject.toml uv.lock README.md LICENSE NOTICE ./
COPY src ./src
# the packages come in the versions of uv.lock, the ones the tests run with; to raise them,
# run `uv lock --upgrade` and the tests first
RUN uv sync --frozen --no-dev --extra server --no-editable

FROM python:3.15-slim
COPY --from=build /app /app

RUN useradd --system --uid 10001 --home-dir /data --no-create-home vocabbot \
    && mkdir -p /data && chown vocabbot:vocabbot /data
USER vocabbot
WORKDIR /data

# only the reverse proxy reaches the container, so it may set X-Forwarded-For
ENV PATH=/app/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    VOCABBOT_SERVER_DATA=/data \
    VOCABBOT_SERVER_HOST=0.0.0.0 \
    VOCABBOT_SERVER_PORT=8000 \
    VOCABBOT_SERVER_PROXIES=*

EXPOSE 8000
VOLUME ["/data"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]
CMD ["vocabbot-server", "serve"]
