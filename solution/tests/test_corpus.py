"""Only the HR documents may be indexed. The second test inspects whatever index exists in the database."""
import os
import sys
from pathlib import Path

import psycopg
import pytest
from psycopg import sql

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import corpus  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
ADMIN = os.getenv("ADMIN_DATABASE_URL", "postgresql://postgres:postgres@127.0.0.1:5433/mednumtrust")
PATH_COLUMNS = ("source_path", "source", "path", "file_path", "file")


@pytest.mark.parametrize("path", [
    "docs/PROJECT_SUMMARY.md", "docs/journal/core.md", "README.md", "eval/questions_dev.jsonl", "solution/README.md",
    "data/hris/employees.csv", "data/hris/schema.sql", "data/nl2sql_seed/business_rules.md", "data/sharepoint/../hris/schema.sql",
])
def test_other_files_are_refused(path):
    with pytest.raises(corpus.NotInCorpus):
        corpus.check(REPO / path)
    with pytest.raises(corpus.NotInCorpus):
        corpus.check("../../" + path)


def test_hr_documents_are_accepted():
    assert corpus.check("Intranet/faq-rh.html") == "Intranet/faq-rh.html"
    assert corpus.check(REPO / "data/sharepoint/Intranet/faq-rh.html") == "Intranet/faq-rh.html"
    assert len(corpus.documents()) > 10


def test_every_indexed_source_is_in_the_corpus():
    """Any table of schema app that holds vectors must say where each row comes from, and that must be the corpus."""
    try:
        con = psycopg.connect(ADMIN, connect_timeout=3)
    except psycopg.OperationalError:
        pytest.skip("no database")
    with con:
        tables = [r[0] for r in con.execute(
            "SELECT table_name FROM information_schema.columns WHERE table_schema = 'app' AND udt_name = 'vector'")]
        # kb_embeddings is built from corpus.KB_SOURCES (tests/nl2sql); knowledge_items holds definitions written by users and
        # screened by learning/ (tests/learning), never a file.
        for table in set(tables) - {"kb_embeddings", "knowledge_items"}:
            columns = {r[0] for r in con.execute("SELECT column_name FROM information_schema.columns "
                                                 "WHERE table_schema = 'app' AND table_name = %s", (table,))}
            column = next((c for c in PATH_COLUMNS if c in columns), None)
            assert column, f"app.{table} holds vectors but no source path ({', '.join(PATH_COLUMNS)})"
            query = sql.SQL("SELECT DISTINCT {} FROM app.{}").format(sql.Identifier(column), sql.Identifier(table))
            for (path,) in con.execute(query).fetchall():
                assert path, f"app.{table} has a row without source path"
                corpus.check(path)
