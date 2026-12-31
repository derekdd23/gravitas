FROM python:3.12-slim

LABEL org.opencontainers.image.source="https://github.com/derekdd23/gravitas" \
      org.opencontainers.image.description="Self-hosted, read-only dashboard and alerts for Lucid cars" \
      org.opencontainers.image.licenses="MIT"

ENV PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore \
    DATA_DIR=/data \
    PORT=8790

WORKDIR /opt/gravitas
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
# a maintainer's tool, run separately with: python -m apiwatch (see README)
COPY apiwatch ./apiwatch

VOLUME /data
EXPOSE 8790
HEALTHCHECK --interval=60s --timeout=5s --start-period=30s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8790/healthz', timeout=4)" || exit 1
CMD ["python", "-m", "app.main"]
