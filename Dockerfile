FROM python:3.12-slim-bookworm

ARG PLAYWRIGHT_VERSION=1.65.2
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    HOME=/tmp

RUN apt-get update \
    && apt-get install -y --no-install-recommends libatomic1 xvfb xauth \
    && pip install --no-cache-dir "playwright==${PLAYWRIGHT_VERSION}" \
    && python -m playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/* \
    && chmod -R a+rX /ms-playwright \
    && useradd --uid 10001 --create-home poster

WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
RUN pip install --no-cache-dir .

USER poster
ENTRYPOINT ["xvfb-run", "-a", "--server-args=-screen 0 1280x720x24 -nolisten tcp", "reddit-poster"]
CMD ["--help"]
