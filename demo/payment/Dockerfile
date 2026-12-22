FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

# Package condivisi di ContractChain e Deployment Gate
COPY shared/ /app/shared/

RUN python -m pip install --no-cache-dir \
    uvicorn==0.54.0 \
    /app/shared \
    /app/shared/contractchain_gate

# Payment Service: v1, v2a e v2b
COPY demo/payment/ /app/demo/payment/

RUN useradd --uid 10001 --create-home appuser
USER appuser

EXPOSE 8000

CMD ["python", "-m", "uvicorn", "demo.payment.app:app", \
     "--host", "0.0.0.0", "--port", "8000", "--lifespan", "on"]
