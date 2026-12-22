FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV HF_HOME=/app/data/tmp/hf_cache

WORKDIR /app

RUN apt-get update && apt-get install -y \
    build-essential \
    curl \
    git \
    bash \
    && rm -rf /var/lib/apt/lists/*

# Create a non-root user
RUN groupadd -r repobrain && useradd -r -g repobrain repobrain

COPY requirements.txt .
COPY requirements-dev.txt .

RUN pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cpu
RUN pip install --no-cache-dir -r requirements-dev.txt
# Keep kombu compatible with pinned celery==5.4.0 and redis==5.2.1 (kombu 5.7+ requires redis>=6.1.0)
RUN pip install --no-cache-dir "kombu>=5.4.0,<5.5.0" tree-sitter-java "tree-sitter-go>=0.23.0"

COPY alembic.ini pyproject.toml ./
COPY alembic/ ./alembic/
COPY app/ ./app/
COPY scripts/ ./scripts/
COPY tests/ ./tests/

# Ensure the data directories exist and are owned by the non-root user
RUN mkdir -p /app/data/repos /app/data/tmp \
    && chown -R repobrain:repobrain /app

USER repobrain

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]