# Your solution goes here

Suggested layout (adapt freely):

```
solution/
├── docker-compose.yml        # db (PostgreSQL + pgvector) + api, one-command start
├── ingestion/                # PDF / HTML / OCR-VLM / chunking → SQL
├── nl2sql/                   # Datrics KB training, retrieval, generation, validation
├── rag/                      # document retrieval, reranking, citations
├── guardrails/               # input, data-layer access control, output filters
├── memory/                   # short-term, long-term, feedback learning
├── api/                      # POST /chat, POST /feedback
├── monitoring/               # logs + dashboard
└── benchmarks/               # your own evaluation sets and notebooks
```

The jury starts your system with `docker compose up` from this folder and calls `http://<host>:8000/chat`.
