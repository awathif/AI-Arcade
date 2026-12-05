FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY gateway/requirements.txt /app/gateway/requirements.txt
RUN --mount=type=cache,target=/root/.cache/pip python -m pip install --timeout 90 -r /app/gateway/requirements.txt
COPY shared /app/shared
COPY harness/guard.py /app/harness/guard.py
COPY gateway /app/gateway
CMD ["uvicorn", "gateway.main:app", "--no-proxy-headers", "--host", "0.0.0.0", "--port", "8000"]
