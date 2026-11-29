FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends build-essential libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.lock.txt pyproject.toml ./
RUN pip install -r requirements.lock.txt
COPY sportsintel ./sportsintel
COPY scripts ./scripts
COPY tests ./tests
RUN pip install --no-deps -e .
RUN useradd -m engine && mkdir -p /app/data && chown -R engine /app
USER engine
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:8000/health')"
CMD ["uvicorn", "sportsintel.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
