# Only the requirements files, so that a change in the code does not reinstall every library.
FROM python:3.12-slim AS requirements
COPY . /ctx
RUN mkdir /out && cd /ctx && for f in */requirements.txt; do cp "$f" "/out/$(dirname "$f").txt"; done

FROM python:3.12-slim

# Tesseract + French: OCR of the scanned health-insurance agreement.
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-fra \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /srv
COPY api/requirements.txt api/requirements.txt
RUN pip install --no-cache-dir -r api/requirements.txt

# Other packages (guardrails, ingestion, nl2sql...) can ship their own requirements.txt: installed if it exists.
COPY --from=requirements /out /requirements
RUN --mount=type=cache,target=/root/.cache/pip \
    for f in /requirements/*.txt; do [ "$f" = /requirements/api.txt ] || pip install -r "$f" || exit 1; done

# Everything at once: folders owned by teammates are picked up when they exist, without editing this file.
COPY . .

ENV PYTHONPATH=/srv PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
# The folder exists with the right owner, so that the volume mounted there is writable by this user.
RUN useradd --system --uid 10001 mnt && mkdir -p /models/hf && chown -R mnt /models
USER mnt
EXPOSE 8000
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
