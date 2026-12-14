FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py wechat.py accounts.py settings.py mcp_bridge.py ./
COPY web ./web

RUN useradd --system --uid 10001 --no-create-home app \
    && mkdir -p /app/data /app/run \
    && chown -R app /app

USER app

ENV HOST=0.0.0.0 \
    PORT=8091 \
    WORKERS=2

EXPOSE 8091

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request,sys;sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8091/mcp',timeout=3).status==200 else 1)"

CMD ["sh", "-c", "exec python -m uvicorn main:app --host \"$HOST\" --port \"$PORT\" --workers \"$WORKERS\" --proxy-headers --forwarded-allow-ips=\"${TRUSTED_PROXIES:-*}\""]
