FROM python:3.12-slim

LABEL org.opencontainers.image.source="https://github.com/algebrainx/strategy-lab"
LABEL org.opencontainers.image.licenses="MIT"
LABEL org.opencontainers.image.description="Local backtesting engine, strategy gallery and MCP server (synthetic demo data)"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    STRATLAB_DATA_DIR=/data

RUN useradd --create-home --uid 10001 app \
    && mkdir -p /data && chown app /data

COPY stratlab /app/stratlab

WORKDIR /app
USER app
VOLUME ["/data"]
# `serve` listens on 127.0.0.1 by default, which is unreachable from outside a
# container. Inside Docker pass `--host 0.0.0.0` and publish the port on the
# loopback interface of the host only: -p 127.0.0.1:8765:8765
EXPOSE 8765
ENTRYPOINT ["python", "-m", "stratlab"]
CMD ["--help"]
