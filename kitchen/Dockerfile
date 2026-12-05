FROM python:3.12-slim
WORKDIR /app/kitchen
ENV PYTHONPATH=/app PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY shared /app/shared
COPY harness/guard.py /app/harness/guard.py
COPY kitchen/requirements.txt .
RUN --mount=type=cache,target=/root/.cache/pip python -m pip install --timeout 90 /app/shared -r requirements.txt
COPY kitchen/*.py .
EXPOSE 8302
CMD ["python", "-m", "uvicorn", "main:app", "--no-proxy-headers", "--host", "0.0.0.0", "--port", "8302"]
