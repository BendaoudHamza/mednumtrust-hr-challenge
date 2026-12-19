# Monitoring dashboard (step 7). Its own image: Streamlit and the API's FastAPI need different Starlette versions.
# Only what the dashboard imports: itself, core (secrets), api.safety and api.no_echo (output guard, markup) and the
# guardrails package for scan_output. No model, no HRIS loader, no other code.
FROM python:3.12-slim
WORKDIR /srv
COPY dashboard/requirements-dashboard.txt /tmp/requirements-dashboard.txt
RUN pip install --no-cache-dir -r /tmp/requirements-dashboard.txt
COPY core core
COPY api/__init__.py api/safety.py api/no_echo.py api/
COPY guardrails guardrails
COPY dashboard dashboard
ENV PYTHONPATH=/srv PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/tmp
RUN useradd --system --uid 10002 dashboard
USER dashboard
EXPOSE 8501
CMD ["streamlit", "run", "dashboard/app.py", "--server.address=0.0.0.0", "--server.port=8501", \
     "--server.headless=true", "--browser.gatherUsageStats=false"]
