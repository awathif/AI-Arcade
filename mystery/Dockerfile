FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY shared /app/shared
COPY harness/guard.py /app/harness/guard.py
COPY mystery/pyproject.toml mystery/*.py /app/mystery/
COPY mystery/data /app/mystery/data
RUN --mount=type=cache,target=/root/.cache/pip python -m pip install --timeout 90 /app/shared /app/mystery
EXPOSE 8301
CMD ["python", "-m", "uvicorn", "mystery.main:app", "--no-proxy-headers", "--host", "0.0.0.0", "--port", "8301"]
