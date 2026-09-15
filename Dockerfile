FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY traction_validation ./traction_validation
RUN useradd --create-home --uid 10001 appuser && mkdir -p /srv/output && chown -R appuser /srv
USER appuser

EXPOSE 8060
# Single worker: the concurrency limit is enforced in-process. Platforms such as Railway inject $PORT.
CMD uvicorn traction_validation.app:app --host 0.0.0.0 --port ${PORT:-8060} --workers 1 --proxy-headers --forwarded-allow-ips="*"
