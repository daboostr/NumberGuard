FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements-cloud.txt /app/requirements-cloud.txt
RUN pip install --no-cache-dir -r /app/requirements-cloud.txt \
    && useradd --system --uid 10001 --no-create-home numberguard
COPY numberguard /app/numberguard
COPY src /app/src
USER 10001
EXPOSE 8000
CMD ["python", "-m", "numberguard.cloud_app"]
