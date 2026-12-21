
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend

WORKDIR /app

# Dipendenze Python
COPY backend/requirements.txt /app/backend/requirements.txt

RUN python -m pip install --no-cache-dir \
    -r /app/backend/requirements.txt

# Package condiviso per OpenAPI
COPY shared/ /app/shared/

RUN python -m pip install --no-cache-dir /app/shared

# Codice applicativo backend
COPY backend/app/ /app/backend/app/

# Directory per i dati persistenti
RUN mkdir -p /app/backend/data \
    && chown -R 10001:10001 /app

USER 10001:10001

EXPOSE 8000

CMD ["python", "-m", "uvicorn", "app.main:app", \
     "--host", "0.0.0.0", \
     "--port", "8000", \
     "--workers", "1", \
     "--lifespan", "on"]
