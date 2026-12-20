"""No test prints a real value when it fails (Yassir's RLS review, finding 7).

A failed plain "assert" lets pytest print its operands, and a long traceback prints the arguments of each function.
Every module that can see real HR rows (database, pipeline, generated SQL) therefore turns assertion rewriting off,
and conftest.py makes tracebacks short. Both are checked here, the second by running pytest on a planted failure.
"""

import ast
import re
import subprocess
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
# What lets a test module see real rows. Yassir's folders (guardrails, ingestion) are his and use invented data.
REAL_DATA = re.compile(
    r"reader\(|execution\.run\(|\bADMIN\b|\bsecret\(|nl2sql\.answer\(|service\.answer\(|pipeline\.answer\(|"
    r"TestClient|_guard_output\(|corroborate\.|query_pool|pool\(\"query"
)
OURS = [
    f
    for f in sorted(TESTS.rglob("test_*.py"))
    if f.relative_to(TESTS).parts[0] not in ("guardrails", "ingestion") and f.name != Path(__file__).name
]


@pytest.mark.parametrize(
    "module", [f for f in OURS if REAL_DATA.search(f.read_text(encoding="utf-8"))], ids=lambda f: str(f.relative_to(TESTS))
)
def test_a_module_that_sees_real_rows_is_not_rewritten(module):
    doc = ast.get_docstring(ast.parse(module.read_text(encoding="utf-8"))) or ""
    assert "PYTEST_DONT_REWRITE" in doc


def test_a_failed_assertion_prints_neither_its_operands_nor_the_arguments(tmp_path):
    planted = "PLANTED-7f3a9c-value"
    # The same setting as conftest.py, which the planted run cannot import (it needs the database).
    configure = re.search(r"def pytest_configure\(config\):.*?\n\n", (TESTS / "conftest.py").read_text(encoding="utf-8"), re.S)
    (tmp_path / "conftest.py").write_text(configure.group(0), encoding="utf-8")
    (tmp_path / "test_planted.py").write_text(
        '"""PYTEST_DONT_REWRITE"""\n'
        "def helper(row):\n    assert row == 'other'\n\n"
        f"def test_one():\n    row = {planted!r}\n    helper(row)\n\n"
        f"def test_two():\n    out = {{'answer': {planted!r}, 'refused': False}}\n    assert out['refused']\n",
        encoding="utf-8",
    )
    run = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(tmp_path)],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        timeout=120,
    )
    assert "2 failed" in run.stdout
    assert planted not in run.stdout + run.stderr
