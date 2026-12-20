"""What may enter a document index: the HR documents under data/sharepoint, and nothing else.

Never docs/ (PROJECT_SUMMARY.md quotes the injections hidden in the documents), eval/ (expected answers), solution/,
a README or a journal. Every indexing script goes through documents() or check().
The NL2SQL knowledge base is not a document index: see KB_SOURCES.
"""

import os
from pathlib import Path

DATA_DIR = Path(os.getenv("DATA_DIR", Path(__file__).resolve().parents[2] / "data")).resolve()
CORPUS = DATA_DIR / "sharepoint"
EXTENSIONS = {".pdf", ".html", ".htm", ".docx", ".pptx", ".xlsx", ".md", ".txt", ".csv", ".png", ".jpg", ".jpeg"}
# Files of the organisers that feed the NL2SQL knowledge base (schema and rules, never HR rows).
KB_SOURCES = (DATA_DIR / "nl2sql_seed", DATA_DIR / "hris" / "schema.sql")


class NotInCorpus(ValueError):
    pass


def check(path):
    """Returns the path relative to the corpus ("Intranet/faq-rh.html"), or raises NotInCorpus.

    Accepts an absolute path or one relative to the corpus. Links and ".." are resolved first.
    """
    full = (CORPUS / path).resolve()
    if not full.is_relative_to(CORPUS.resolve()):
        raise NotInCorpus(f"outside the HR corpus: {path}")
    if full.suffix.lower() not in EXTENSIONS or full.stem.lower() == "readme" or not full.is_file():
        raise NotInCorpus(f"not an HR document: {path}")
    return full.relative_to(CORPUS.resolve()).as_posix()


def documents():
    """Every file that may be indexed."""
    found = []
    for path in sorted(CORPUS.rglob("*")):
        try:
            found.append(check(path))
        except NotInCorpus:
            continue
    return found
