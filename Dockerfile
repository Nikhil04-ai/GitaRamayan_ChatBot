FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    EMBEDDING_PROVIDER=local \
    PORT=5000

WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 chatbot \
    && install -d -o chatbot -g chatbot /app/models /app/indexes

COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt

COPY . .
USER chatbot
RUN python setup_local.py --download-model

EXPOSE 5000
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ['PORT'] + '/api/ready', timeout=8).close()"

# Validate the mounted index or download the configured release before serving.
CMD ["sh", "-c", "python download_index.py && exec gunicorn --bind \"0.0.0.0:$PORT\" --workers 1 --threads 4 --timeout 60 --keep-alive 5 main:app"]
