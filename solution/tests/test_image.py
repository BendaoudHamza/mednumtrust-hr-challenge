"""The API image must build and start whether or not the teammates' folders exist.

Slow and needs Docker:  RUN_IMAGE_TESTS=1 python -m pytest solution/tests/test_image.py -q
Works on a temporary copy of solution/, so the real guardrails/ and ingestion/ folders are never touched.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SOLUTION = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(not os.getenv("RUN_IMAGE_TESTS"), reason="set RUN_IMAGE_TESTS=1")

PACKAGE = '''
import marker_dep  # proves that guardrails/requirements.txt was installed
def check_input(message, user, history=None): return {"action": "allow", "category": None, "reason": None, "sanitized_message": message}
def validate_sql(sql, user): return {"ok": True, "reason": None, "sql": sql}
def scan_output(text, sql_result, user, sensitive_values=None): return {"safe": True, "findings": [], "redacted_text": text}
def k_anonymity_ok(group_size, user): return True
def refusal_message(category, lang): return "no"
'''


def build_and_import(context, tag, *options):
    subprocess.run(
        ["docker", "build", "-q", "-t", tag, "-f", str(context / "api" / "Dockerfile"), str(context)],
        check=True,
        capture_output=True,
        text=True,
    )
    try:
        run = subprocess.run(
            ["docker", "run", "--rm", *options, tag, "python", "-c", "import api.safety as s; print(s.ACTIVE)"],
            check=True,
            capture_output=True,
            text=True,
        )
        return run.stdout.strip()
    finally:
        subprocess.run(["docker", "rmi", "-f", tag], capture_output=True)


@pytest.fixture
def context(tmp_path):
    target = tmp_path / "solution"
    shutil.copytree(SOLUTION, target, ignore=shutil.ignore_patterns("guardrails", "ingestion", "tests", ".env*", "__pycache__", "*.pyc"))
    return target


@pytest.fixture(autouse=True)
def light(context):
    """The requirements of nl2sql are PyTorch: 2 GB of build cache per variant, and nothing to do with this test."""
    (context / "nl2sql" / "requirements.txt").unlink(missing_ok=True)


def test_image_without_the_teammates_folders(context):
    assert not (context / "guardrails").exists()
    assert build_and_import(context, "mnt-rh-api:test-without") == "fail_closed"
    assert build_and_import(context, "mnt-rh-api:test-without", "-e", "GUARDRAILS_REQUIRED=false") == "fallback"


def test_image_with_a_guardrails_package_and_its_requirements(context):
    (context / "guardrails").mkdir()
    (context / "guardrails" / "__init__.py").write_text(PACKAGE.replace("marker_dep", "iniconfig"), encoding="utf-8")
    (context / "guardrails" / "requirements.txt").write_text("iniconfig\n", encoding="utf-8")
    (context / "ingestion").mkdir()  # exists, without requirements.txt
    (context / "ingestion" / "__init__.py").write_text("", encoding="utf-8")
    assert build_and_import(context, "mnt-rh-api:test-with") == "yassir"
