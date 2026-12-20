# React console (chat demo + monitoring). Two stages: Node builds the web app, a small Python image serves it with the
# console server. Node, npm and node_modules never reach the final image. IBM Plex is bundled in the build (no CDN).
# Only what the server imports: itself, dashboard.data (monitoring queries), core (secrets), api.safety and api.no_echo
# (masking of question excerpts) and the guardrails package for scan_output. No model, no HR loader, no other code.
FROM node:22-slim AS web
WORKDIR /web
COPY console/web/package.json console/web/package-lock.json ./
RUN npm ci --no-audit --no-fund --ignore-scripts
COPY console/web/index.html console/web/vite.config.ts console/web/tsconfig.json ./
COPY console/web/src src
COPY console/web/public public
RUN npm run build

FROM python:3.12-slim
WORKDIR /srv
COPY console/requirements-console.txt /tmp/requirements-console.txt
RUN pip install --no-cache-dir -r /tmp/requirements-console.txt
COPY core core
COPY api/__init__.py api/safety.py api/no_echo.py api/
COPY guardrails guardrails
COPY dashboard/__init__.py dashboard/data.py dashboard/
COPY console/__init__.py console/
COPY console/server console/server
COPY --from=web /web/dist console/web/dist
ENV PYTHONPATH=/srv PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/tmp
RUN useradd --system --uid 10003 console
USER console
EXPOSE 3000
CMD ["uvicorn", "console.server.app:app", "--host", "0.0.0.0", "--port", "3000", "--no-server-header", "--log-level", "warning"]
