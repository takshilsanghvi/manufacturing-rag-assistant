# Manufacturing assistant - local V1 prototype

A portfolio RAG prototype using synthetic manufacturing manuals for three machines.
Includes source routing, machine-scoped retrieval, cited answers, access controls,
and an admin observability dashboard. The sample manuals are fictional demo data.
For a new checkout, follow **Environment and fresh installation** below, ingest
the sample manuals, then create your administrator using the bootstrap command.

Workers sign in, select an authorized machine, start/resume a conversation, and
ask questions using that machine's manuals. Answers include validated citations,
page/section references, source passages and authenticated PDF downloads. Admins
create workers, grant machine access and review question activity.

All seven PDFs are unchanged and indexed. Shared safety is represented by general
rules plus selected-machine excerpts. There is no document upload/update workflow.

## Start the prototype

The project `.venv` and manual index are already prepared on this computer.
From the project folder, choose your first administrator credentials once:

```sh
.venv/bin/python -m scripts.bootstrap_admin
```

The password prompt is hidden. Use ASCII characters for this local Basic-auth
prototype. There is no default password; setup refuses to create a second admin.

Start FastAPI in one terminal:

```sh
.venv/bin/python -m uvicorn backend.app.main:create_app --factory --host 127.0.0.1 --port 8000
```

Start Streamlit in another terminal:

```sh
.venv/bin/python -m streamlit run frontend/app.py --server.address 127.0.0.1
```

Open [the app](http://127.0.0.1:8501). Sign in as admin, create a worker and grant
machine access and choose the worker's password in the form. Sign out, sign in as
the worker and select a machine in the left sidebar. Type a question directly
or click **New conversation**. History stays in the sidebar, with titles from
the first question. Try “What does E101
mean and what should I check?” Inspect the citations and supporting passages.

Each conversation stays tied to one machine. Workers see only their own history,
subject to current machine grants. Admins can review all queries and responses.
No automatic history deletion or deletion UI is implemented in this local MVP;
long-term retention remains a future decision.

## Environment and fresh installation

`.env` contains your private API key and local paths. `.env.example` is the safe
template. The approved models are `text-embedding-3-small` for embeddings, `gpt-6-luna` for
routing (`OPENAI_ROUTER_MODEL`), and `gpt-6.1-sol` for answers.
SQLite and Chroma live in `runtime/`. OS environment variables override `.env`.
Never paste keys into chat or commit `.env` or `runtime/`.

For a fresh environment, using Python 3.11 or later:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock.txt
cp .env.example .env
# Edit .env locally to add your key before provider commands.
python -m scripts.check_models
python -m scripts.ingest_manuals
python -m scripts.bootstrap_admin
```

Copy the template only on a fresh installation; preserve an existing configured
`.env`. `requirements.txt` pins direct dependencies; `requirements.lock.txt`
records the full tested environment. Login and PDF preview do not need OpenAI.
Embeddings and answers require account access and quota for the approved models.

## Ingestion, retrieval and answers

```sh
.venv/bin/python -m backend.app.ingestion.extract
.venv/bin/python -m scripts.ingest_manuals
```

The preview is offline. Ingestion verifies PDF hashes and produces 60 machine-scoped
chunks (45 machine-manual sections plus 15 safety projections), at 1536 dimensions. Chunks
retain machine, document type (safety/maintenance/quality), document ID, filename,
revision, PDF page, printed label, section, source scope and stable IDs. Large future
sections trigger review rather than silent splitting. Only the inspected layouts
are supported. A draft Chroma collection becomes active in SQLite only after
all records are stored. Repeated identical ingestion skips embedding. Changed
sources/configuration are rejected; V1 has no update feature.

FastAPI checks machine authorization first. A regular GPT-6 Luna Responses API
call classifies the question into one or more document types using a strict
structured schema. An uncertain, empty, invalid, declined or failed route searches
all three types within the same authorized machine. If a category-filtered search
returns no evidence, retrieval broadens to all three types for that machine.
The router cannot choose machines or supply arbitrary database filters. Its
model, categories and fallback reason are saved in activity records. It has a
15-second timeout, low reasoning, a 1024-token output budget and no SDK retry.

Exact alarm-code matches
are prioritized, then combined with cosine semantic matches; duplicates are
removed and at most four sections are returned. No reranker or arbitrary
similarity cutoff is used. Follow-ups use the last two worker questions for
retrieval and the last six turns for generation. History is never technical
evidence. Explicit conflicting machine/floor references trigger clarification.

GPT-6.1 Sol uses structured output with a 4096-token output budget and provider
default reasoning. Responses use `store=False`; this is separate from OpenAI's
provider data-retention policies. Incomplete output, invalid structure, missing
citations or unknown source IDs produce a saved error, not an answer. Workers
can retry manually; there is no extra model repair call. The SDK may retry
transient provider failures. Unsupported questions use the required abstention
message; partial answers separate supported claims from missing information.

Source expanders show the actual supplied passage and document/page/section.
**Get source PDF** checks authorization again before downloading the manual;
use the displayed page reference to inspect the cited page. Safety citations show
the authorized excerpt; the full multi-machine handbook is not downloadable in
the worker UI. Missing details are not filled from general model knowledge. Citation identity checks do not prove that every
claim is semantically supported; evaluation and review remain necessary.

Both indexing and queries use the same embedding adapter/configuration. Changing
embedding models or dimensions requires a compatible index rebuild. Changing
only the answer model does not require re-embedding. Future migration/update
workflows require review before implementation.

## Folder guide

- `data/manuals/`: original PDFs and reviewed manifest.
- `backend/app/api/`: identity, grants, conversations, evidence, activity and PDF endpoints.
- `backend/app/core/`: environment settings, with API keys excluded from repr output.
- `backend/app/schemas/`: API and model-output contracts.
- `backend/app/auth/`: password hashes and backend authorization dependencies.
- `backend/app/persistence/`: SQLite transactions, accounts, grants, history and activity.
- `backend/app/ingestion/`: PDF extraction, complete sections and chunk provenance.
- `backend/app/retrieval/`: Chroma activation and machine-filtered search.
- `backend/app/generation/`: shared embeddings, cited answers and chat orchestration.
- `frontend/`: Streamlit login/admin UI, worker chat and activity views.
- `scripts/`: bootstrap, model check, ingestion and optional live evaluations.
- `tests/unit/`: offline tests, including Streamlit workflows with fake providers.
- `tests/evaluation/`: cases kept outside the retrieval corpus.
- `docs/`: original brief, inspection, decisions and validation.
- `runtime/`: ignored database, index and evaluation results.

## Verification

```sh
.venv/bin/python -m unittest discover -s tests/unit -v
.venv/bin/python -m pip check
```

Optional live checks make billable API calls:

```sh
.venv/bin/python -m scripts.evaluate_retrieval
.venv/bin/python -m scripts.evaluate_answers
.venv/bin/python -m scripts.evaluate_routing
```

Results are saved under `runtime/evaluation/`. Do not index evaluation files.
See `docs/validation.md` for checks and limits.

## Local-only boundaries

Run one FastAPI process and keep both services bound to 127.0.0.1. Basic auth
verifies passwords on every request; Streamlit keeps credentials only in active
session memory. Sign-out clears UI state but does not revoke a password being
used by another client. Passwords are stored as Argon2id hashes.

Password reset, account deactivation/deletion, document updates, OCR, arbitrary
PDF layouts, SSO and deployment security are deferred. Admin activity is paged;
worker history is currently loaded in full. The updated admin interface has been visually checked in the browser; worker
chat and sidebar history are covered by Streamlit workflow tests. [Local API docs](http://127.0.0.1:8000/docs) describe the contracts.

For an installation with the original six-document index, run the reviewed
one-time upgrade: `.venv/bin/python -m scripts.ingest_manuals --include-safety`.
Fresh installations and already-upgraded indexes use the normal ingestion command.

## Admin observability

Select **Observability** in the administrator sidebar. Filter accepted chat
requests by rolling time window and machine. The page shows request/outcome
counts, active users, routing categories/fallbacks, average and nearest-rank p95
latency, returned token usage by stage, and recent request details. Request IDs
link to the existing question/answer, source IDs and configuration record.

Metrics are persisted inside existing SQLite turn configuration JSON. No external
telemetry service or extra prompt/credential logging is introduced. Only admins
can call `/admin/observability` and `/admin/observability/traces/{turn_id}`.
Historical requests have no retrospective latency/token estimates. New timings
cover server pipeline work, excluding HTTP auth, browser rendering and the final
DB write; retrieval includes query embedding. p95 is unstable on small samples.

Token counters include only reported usage for instrumented chat requests, not
account-wide billing, ingestion, evaluation calls or unreported failed/retried
requests. SDK call counts exclude internal retry attempts. Saved development
evaluation results are displayed separately, with their saved date and explicit
labels that they are not live or gold-set answer accuracy. Refreshing this page
is read-only and makes no OpenAI calls.

Optional billable telemetry smoke check using disposable accounts/history:
`.venv/bin/python -m scripts.check_observability`. It reads the existing index,
leaves production accounts/history untouched, and saves only timing/usage results
to `runtime/evaluation/observability_smoke.json`.
