"""Turns the HR documents of data/sharepoint into chunks and tables for the retrieval.

    python -m ingestion.build        writes solution/ingestion/out
    python -m ingestion.validate     checks it
    python -m ingestion.benchmark    compares the chunking strategies

The documents are untrusted: nothing found in them is ever followed, and what a reader cannot see is removed and reported.
"""
