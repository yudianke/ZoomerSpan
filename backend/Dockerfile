# ZoomerSpan API. Build context is the repository root (see docker-compose.yml).
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app/backend
# OCR for scanned PDFs (OCR_PROVIDER=tesseract). More languages: add tesseract-ocr-<code> packages.
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.txt ./
RUN python -m pip install -r requirements.txt
# The visual engine reads its bundled demo art from /app/assets (two levels above app/visuals).
COPY assets /app/assets
COPY backend /app/backend
# SQLite, agent cache and settings.json live in data/, images in media/: mount volumes there.
RUN mkdir -p data media && useradd --create-home zs && chown -R zs /app
USER zs
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=2).status==200 else 1)"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
