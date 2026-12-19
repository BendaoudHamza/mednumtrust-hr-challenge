FROM python:3.12-slim

# Tesseract + French: OCR of the scanned health-insurance agreement.
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-fra \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /srv
COPY api/requirements.txt api/requirements.txt
RUN pip install --no-cache-dir -r api/requirements.txt

# Other packages (guardrails, ingestion, router, ...) can ship their own requirements.txt.
RUN --mount=type=bind,source=.,target=/ctx --mount=type=cache,target=/root/.cache/pip \
    for f in /ctx/*/requirements.txt; do [ "$f" = /ctx/api/requirements.txt ] || [ ! -f "$f" ] || pip install -r "$f" || exit 1; done

# Everything at once: folders owned by teammates are picked up when they exist, without editing this file.
COPY . .

ENV PYTHONPATH=/srv PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN useradd --system --uid 10001 mnt
USER mnt
EXPOSE 8000
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
