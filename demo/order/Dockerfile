FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

RUN python -m pip install --no-cache-dir \
    fastapi==0.146.0 \
    pydantic==2.14.1 \
    uvicorn==0.54.0 \
    httpx==0.28.1

COPY demo/order/ /app/demo/order/

RUN useradd --uid 10001 --create-home appuser
USER appuser

EXPOSE 8000

CMD ["python", "-m", "uvicorn", "demo.order.app:app", \
     "--host", "0.0.0.0", "--port", "8000"]
