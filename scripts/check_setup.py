#!/usr/bin/env python3
"""Check that your machine is ready for the challenge.  python scripts/check_setup.py"""
import importlib, os, shutil, sqlite3, subprocess, sys, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ok_all = True
def show(ok, label, hint=""):
    global ok_all
    ok_all &= ok or hint.startswith("(optional")
    print(("  [OK]   " if ok else "  [--]   ") + label + ("" if ok else f"   -> {hint}"))

print("Python")
show(sys.version_info >= (3, 10), f"Python {sys.version.split()[0]} (3.11 or 3.12 recommended)", "install Python 3.11+")

print("Data")
db = ROOT / "data" / "hris" / "mednumtrust_hr.db"
try:
    n = sqlite3.connect(db).execute("SELECT COUNT(*) FROM employees").fetchone()[0]
    show(n == 218, f"reference SQLite DB readable ({n} employees)", "re-clone the repository")
except Exception as e:
    show(False, "reference SQLite DB", str(e))
show(len(list((ROOT / "data" / "sharepoint").rglob("*.pdf"))) == 7, "7 PDF documents present", "re-clone the repository")

print("Python packages (requirements.txt)")
for mod, pkg in [("pandas", "pandas"), ("sqlalchemy", "sqlalchemy"), ("psycopg", "psycopg[binary]"), ("sqlglot", "sqlglot"),
                 ("fitz", "pymupdf"), ("pdfplumber", "pdfplumber"), ("bs4", "beautifulsoup4"), ("pytesseract", "pytesseract"),
                 ("sentence_transformers", "sentence-transformers"), ("rank_bm25", "rank-bm25"), ("rapidfuzz", "rapidfuzz"),
                 ("fastapi", "fastapi"), ("uvicorn", "uvicorn"), ("streamlit", "streamlit")]:
    try:
        importlib.import_module(mod); show(True, pkg)
    except Exception:
        show(False, pkg, "pip install -r requirements.txt")

print("System tools")
tess = shutil.which("tesseract")
if tess:
    langs = subprocess.run([tess, "--list-langs"], capture_output=True, text=True).stdout
    show("fra" in langs, "Tesseract OCR with French (fra)", "install the French language pack (tesseract-ocr-fra)")
else:
    show(False, "Tesseract OCR", "(optional if you use a VLM or another OCR) see PREREQUIS.md")
show(bool(shutil.which("docker")), "Docker", "(optional but recommended) install Docker Desktop")
show(bool(shutil.which("git")), "Git", "install Git")

print("Services")
def reach(url):
    try: urllib.request.urlopen(url, timeout=2); return True
    except Exception: return False
show(reach("http://localhost:11434/api/tags"), "Ollama on localhost:11434", "(optional) ollama serve, or use an API key")
try:
    import psycopg
    url = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/mednumtrust")
    with psycopg.connect(url, connect_timeout=3) as c:
        v = c.execute("SELECT extversion FROM pg_extension WHERE extname='vector'").fetchone()
    show(True, "PostgreSQL reachable" + (" (pgvector installed)" if v else " (run: CREATE EXTENSION vector;)"))
except Exception:
    show(False, "PostgreSQL", "(optional: SQLite also accepted) docker compose -f infra/docker-compose.yml up -d")

print("\nReady!" if ok_all else "\nSome required items are missing (see hints above).")
