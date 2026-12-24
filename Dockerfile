# Stage 1: Builder
FROM python:3.13-slim as builder

WORKDIR /app

# Install system build dependencies
RUN apt-get update && apt-get install -y --no-install-recommends gcc python3-dev

# Copy and install Python dependencies
COPY requirements.txt .
RUN pip wheel --no-cache-dir --no-deps --wheel-dir /app/wheels -r requirements.txt

# Stage 2: Production
FROM python:3.13-slim

WORKDIR /app

# Create a non-root user for security
RUN useradd -m -s /bin/bash echonode && chown -R echonode /app
USER echonode

# Copy compiled wheels from builder and install
COPY --from=builder /app/wheels /wheels
COPY --from=builder /app/requirements.txt .
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch && \
    pip install --no-cache-dir /wheels/* && \
    python -m uvicorn --version

# Copy application code
COPY ./app /app/app

# Expose the Uvicorn port
EXPOSE 8000

# Use exec form to allow graceful shutdown
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
