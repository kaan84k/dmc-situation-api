# Builder stage
FROM python:3.11-slim AS builder

WORKDIR /app
COPY requirements.txt pyproject.toml .
RUN pip install --upgrade pip && \
    pip install --prefix=/install -r requirements.txt

# Runtime stage
FROM python:3.11-slim AS runtime

# Create non-root user
RUN useradd -m appuser
WORKDIR /app

# Copy installed packages
COPY --from=builder /install /usr/local

# Copy application code
COPY app app
COPY scripts scripts
COPY README.md README.md

USER appuser

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD curl -f http://127.0.0.1:8000/health || exit 1

CMD ["uvicorn", "app.api_server:app", "--host", "0.0.0.0", "--port", "8000"]
