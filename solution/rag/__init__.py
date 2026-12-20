"""Answers from the HR documents: rag.answer(question, user, lang, answer_lang, style, facts).

Index: app.doc_chunks and app.doc_tables, loaded by `python -m rag.load` from the output of the ingestion.
"""

from rag.answer import answer
from rag.retrieve import ready

__all__ = ["answer", "ready"]
