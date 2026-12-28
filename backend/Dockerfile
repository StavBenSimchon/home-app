FROM debian:forky-slim@sha256:bb5ddb306e3f22778718ecf5a431d5238d01301ff307429a3f0ca9f3fbd0015c AS base

# --- apt: Python 3.15 + tools + Chrome runtime libs + fonts (Scribd downloader tab) ---
RUN apt-get update && apt-get install -y --no-install-recommends \
        python3.15 \
        python3.15-venv \
        libc6 \
        libc-bin \
        zlib1g \
        ca-certificates \
        curl \
        unzip \
        fonts-liberation \
        fonts-noto-color-emoji \
        libasound2t64 \
        libatk-bridge2.0-0t64 \
        libatk1.0-0t64 \
        libatspi2.0-0t64 \
        libcairo2 \
        libcups2t64 \
        libdbus-1-3 \
        libdrm2 \
        libgbm1 \
        libglib2.0-0t64 \
        libgtk-3-0t64 \
        libnspr4 \
        libnss3 \
        libpango-1.0-0 \
        libvulkan1 \
        libx11-6 \
        libxcb1 \
        libxcomposite1 \
        libxdamage1 \
        libxext6 \
        libxfixes3 \
        libxkbcommon0 \
        libxrandr2 \
        xdg-utils \
    && rm -rf /var/lib/apt/lists/*

# --- Chrome for Testing + matching chromedriver (both same version!) ---
ARG CHROME_VERSION=158.0.8127.36
RUN curl -fsSL "https://storage.googleapis.com/chrome-for-testing-public/${CHROME_VERSION}/linux64/chrome-linux64.zip" -o /tmp/chrome.zip \
    && curl -fsSL "https://storage.googleapis.com/chrome-for-testing-public/${CHROME_VERSION}/linux64/chromedriver-linux64.zip" -o /tmp/chromedriver.zip \
    && unzip -q /tmp/chrome.zip -d /opt \
    && unzip -q /tmp/chromedriver.zip -d /opt \
    && chmod +x /opt/chrome-linux64/chrome \
                /opt/chromedriver-linux64/chromedriver \
    && ln -s /opt/chrome-linux64/chrome /usr/local/bin/chrome \
    && ln -s /opt/chrome-linux64/chrome /usr/local/bin/google-chrome \
    && ln -s /opt/chromedriver-linux64/chromedriver /usr/local/bin/chromedriver \
    && rm /tmp/chrome.zip /tmp/chromedriver.zip

ENV CHROME_BIN=/opt/chrome-linux64/chrome \
    CHROMEDRIVER_PATH=/opt/chromedriver-linux64/chromedriver \
    SCRIBD_HEADLESS=1 \
    SCRIBD_OUTPUT_DIR=/downloads \
    PYTHONUNBUFFERED=1 \
    UV_PYTHON=/usr/bin/python3.15 \
    OTEL_SDK_DISABLED=true \
    OTEL_PYTHON_DISTRO=home_app \
    OTEL_PYTHON_CONFIGURATOR=home_app \
    OTEL_TRACES_EXPORTER=none \
    OTEL_METRICS_EXPORTER=none \
    OTEL_LOGS_EXPORTER=none

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:0.13.15@sha256:9e1afff0fa28872489c48436636abdb8b81f1a7cb4ad2052e73cb28b834f0027 /uv /uvx /bin/

COPY pyproject.toml uv.lock ./
COPY app ./app
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked

COPY . .

FROM base AS test
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --extra dev
CMD ["uv", "run", "--no-sync", "pytest", "-m", "not e2e", "-q"]

FROM base AS dev
CMD ["uv", "run", "--no-sync", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]

FROM base AS prod
CMD ["uv", "run", "--no-sync", "opentelemetry-instrument", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
