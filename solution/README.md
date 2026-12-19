# MNT-RH Assistant

HR chatbot for MedNumTrust. Everything runs locally: PostgreSQL + pgvector, Ollama, and a FastAPI service.
Principle: **the LLM proposes, code checks.**

**Status:** step 1, the skeleton. `/chat` respects the full contract but returns a placeholder answer.

## Start

```bash
cd solution
docker compose up
```

No configuration is needed. The API is ready on <http://localhost:8000> as soon as the database is loaded.
The first start also builds the API image and downloads the Ollama image (3.5 GB) and the models (about 6 GB);
the API already answers meanwhile. Follow the download with `docker compose logs -f models`.

| Need | Command |
|---|---|
| Check the state | `curl http://localhost:8000/health` |
| No NVIDIA GPU | `docker compose -f docker-compose.yml -f docker-compose.cpu.yml up` |
| Rebuild after a code change | `docker compose up --build` |
| Stop, keep data and models | `docker compose down` |
| Stop and delete data **and models** | `docker compose down -v` |

Requirements: Docker with Compose v2.24 or later, about 20 GB of free disk and, for the GPU, an NVIDIA driver with 8 GB of VRAM.

## Services and ports

| Service | Role | Host port | Open to the network |
|---|---|---|---|
| `api` | `POST /chat`, `POST /feedback`, `GET /health` | 8000 | yes |
| `db` | PostgreSQL 16 + pgvector | 5433 | no, loopback only |
| `ollama` | Generation and embeddings | 11435 | no, loopback only |
| `migrate` | One-shot: loads the HRIS, applies migrations | none | no |
| `models` | One-shot: downloads and warms the models | none | no |

5433 and 11435 avoid clashing with a PostgreSQL or an Ollama already installed on the machine.

## Environment variables

All are optional. To change one, copy the root `.env.example` to `solution/.env` and edit it. `.env` is ignored by Git.

| Variable | Default | Use |
|---|---|---|
| `POSTGRES_PASSWORD` | `postgres` | Database owner, used by `migrate` only |
| `API_DB_PASSWORD` | `local_api` | Role `mnt_api`: logs and feedback |
| `CHATBOT_RO_PASSWORD` | `local_ro` | Role `chatbot_ro`: will run the generated SQL |
| `API_PORT`, `DB_PORT`, `OLLAMA_PORT` | 8000, 5433, 11435 | Host ports |
| `GENERATION_MODEL` | `qwen2.5:7b` | Answers and NL2SQL |
| `EMBEDDING_MODEL` | `bge-m3` | Multilingual embeddings |
| `OLLAMA_KEEP_ALIVE` | `24h` | Keeps the models in VRAM |
| `OLLAMA_CONTEXT_LENGTH` | `8192` | Lower it if VRAM is short |

The default passwords are public. They are acceptable only because the database listens on loopback: set your own anywhere else.
`POSTGRES_PASSWORD` is fixed when the volume is created; the two others can change at any start.

## Models

| Model | Use | Where |
|---|---|---|
| `qwen2.5:7b` | Generation, NL2SQL | `ollama` service, GPU |
| `bge-m3` | Embeddings | `ollama` service, GPU |
| `bge-reranker-v2-m3` | Reranking | Planned, not installed yet |
| Tesseract `fra` | OCR of the scanned agreement | API image |
| `qwen2.5vl:7b` | Reading the image-only org chart, offline at ingestion | Developer machine only, never loaded at run time |

## How a start works

`scripts/load_postgres.py` drops the HRIS tables with `CASCADE`, which also destroys every view, grant and policy
built on them. `db/migrate.py` therefore runs on every `up`, in this order:

1. reload the HRIS;
2. create the extension, the roles and the `app` schema;
3. apply `db/persistent/*.sql` **once**: our own tables. They have no foreign key to the HRIS, so logs survive reloads;
4. apply `db/post_load/*.sql` **every time**: which tables `chatbot_ro` may read;
5. apply `db/access/*.sql` **every time**: views and row-level security. The folder may be missing;
6. check, last, that `employee_private`, `app_config` and our own tables are closed to `chatbot_ro`.
   If not, everything since step 2 is rolled back and the API does not start.

## Guardrails

The code only calls `api/safety.py`. It uses the `guardrails` package when it provides `check_input`, `validate_sql`,
`scan_output`, `k_anonymity_ok` and `refusal_message`, otherwise a minimal fallback. `/health` says which one is active:
`"guardrails": "yassir"` or `"fallback"`. If a guardrail raises an exception, the request is refused, not let through.

A package that needs extra libraries ships its own `requirements.txt` in its folder: the image build installs it.

## Code

| Path | Content |
|---|---|
| `core/config.py` | Shared settings, including the reference date 2026-12-01 |
| `api/contract.py` | Request and response models |
| `api/pipeline.py` | Question to answer: the place where router, NL2SQL, RAG and guardrails plug in |
| `api/safety.py` | Single door to the guardrails |
| `api/store.py` | Writes to `app.interactions` and `app.feedback` |
| `db/` | Migration runner and SQL files |
| `models/prepare.py` | Model download and warm-up |
| `tests/` | Contract tests |

**Reference date.** Use `core.config.REFERENCE_DATE` in Python and `app.reference_date()` in SQL, which is generated from it.
A test fails if a module reads the system clock. Log timestamps are the only exception.

## Monitoring

Every question is stored in `app.interactions`: rewritten question, route, retrieved chunks, SQL, latency, tokens,
guardrail decisions and internal failure. `app.interaction_log` adds the latest feedback.
SQL result rows are not stored, only their count; the answer text is, so treat this table as confidential.

```bash
docker compose exec db psql -U postgres -d mednumtrust -c "SELECT created_at, route, latency_ms, question FROM app.interaction_log ORDER BY created_at DESC LIMIT 10"
```

## Development (Python 3.12)

From the repository root. [uv](https://docs.astral.sh/uv/) installs Python 3.12 if it is missing; the system Python stays untouched.

```powershell
uv venv --python 3.12 --seed .venv
.venv\Scripts\activate          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt pytest
python -m pytest solution/tests -q
python eval/evaluate.py --questions eval/questions_dev.jsonl --config eval/eval_config.json --db data/hris/mednumtrust_hr.db --endpoint http://127.0.0.1:8000 --team exit_code --out results/
```

Scores and problems met are in [docs/journal/core.md](../docs/journal/core.md).
