# Manufacturing RAG Assistant

**A document-grounded assistant that helps factory workers find guidance for the machine they operate.**

Workers select an authorized machine and ask questions about safety, maintenance or quality. The assistant retrieves the relevant manual sections and returns an answer with inspectable source passages. Administrators manage machine access and review activity, latency and model usage.

Built with **Python · FastAPI · Streamlit · ChromaDB · SQLite · OpenAI**.

## The problem

The same alarm code can mean different things on different machines. This prototype uses seven synthetic manuals for three machines on separate floors to explore how retrieval, access controls and source citations can keep those answers scoped correctly.

## What I built

- **Source routing.** An LLM selects one or more document types. Uncertainty or a failed route broadens the search within the authorized machine.
- **Hybrid retrieval.** Exact alarm-code matching and semantic search return up to four complete sections, with machine and document-type metadata filters.
- **Grounded responses.** Structured claims reference the supplied evidence. Python validates citation identity and answer structure before display.
- **Access and conversation controls.** Admin-managed machine grants, hashed passwords and one machine per conversation.
- **Operational visibility.** An admin dashboard shows outcomes, stage timings, token counts, routing fallbacks and individual request traces.

## Architecture

```mermaid
flowchart LR
    PDFs[Seven synthetic PDFs] --> Sections[Complete numbered sections]
    Sections --> Embeddings[Embedding model]
    Embeddings --> Chroma[ChromaDB with metadata]
    Worker[Worker question] --> API[FastAPI access check]
    API --> Router[Document-type router]
    Router --> Search[Exact-code and semantic retrieval]
    Chroma --> Search
    Search --> Answer[Answer generation]
    Answer --> Validate[Citation validation]
    Validate --> UI[Streamlit answer and sources]
    API --> SQLite[SQLite accounts and history]
    Validate --> SQLite
    SQLite --> Admin[Admin observability]
```

| Design choice | Purpose |
| --- | --- |
| Complete numbered sections, zero overlap | Keep instructions, conditions and warnings together |
| 60 machine-scoped chunks | Include maintenance, quality and scoped shared safety guidance |
| GPT-6 Luna routing | Separate category selection from answer generation |
| text-embedding-3-small, 1,536 dimensions | Use the same embedding configuration for indexing and search |
| GPT-6.1 Sol answers | Generate concise structured responses from retrieved evidence |
| Partial answers, clarification and abstention | Represent missing or ambiguous information explicitly |

Models are configurable in the environment template and require access through your API account.

## Validation

| Check | Recorded result | Scope |
| --- | --- | --- |
| Offline automated tests | 68 passed | Access controls, ingestion, retrieval logic, citations, UI and telemetry |
| Routing development checks | 8/8 passed | Required categories and uncertainty handling |
| Retrieval development checks | 15/15 passed | Expected source in the top four and machine isolation |
| Answer smoke checks | 7/7 passed | Expected behavior, content checks and citation validation |

The live results are saved development runs on a small synthetic corpus. General answer accuracy requires a larger independent evaluation set. Citation validation establishes source identity, while factual support requires separate review. See [validation details](docs/validation.md).

## Run locally

Use Python 3.11 and an OpenAI API account with access to the configured models.

```sh
git clone https://github.com/takshilsanghvi/manufacturing-rag-assistant.git
cd manufacturing-rag-assistant
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock.txt
cp .env.example .env
```

Add your API key to your local `.env`, then prepare the index and administrator account.

```sh
python -m scripts.check_models
python -m scripts.ingest_manuals
python -m scripts.bootstrap_admin
```

Start the API and UI in separate terminals with the virtual environment activated.

```sh
python -m uvicorn backend.app.main:create_app --factory --host 127.0.0.1 --port 8000
```

```sh
python -m streamlit run frontend/app.py --server.address 127.0.0.1
```

Open [localhost:8501](http://127.0.0.1:8501). Sign in as the administrator, create a worker and assign machine access. Sign in as that worker to try the chat.

## Try the workflow

1. Select **MX-101** and ask “What does E101 mean and what should I check?”
2. Open a separate conversation for **PR-202** and ask the same question.
3. Compare the cited passages to see how the machine filter changes the evidence.
4. Ask for an unsupported detail, such as an exact bolt torque, and inspect the response.
5. Review the request under the administrator's **Observability** view.

## Test

```sh
python -m unittest discover -s tests/unit -v
python -m pip check
```

Optional live evaluations make billable API requests.

```sh
python -m scripts.evaluate_routing
python -m scripts.evaluate_retrieval
python -m scripts.evaluate_answers
```

## Explore the code

| Location | Responsibility |
| --- | --- |
| `backend/app/ingestion/` | PDF extraction, section chunking and safety scoping |
| `backend/app/retrieval/` | Routing, index activation and evidence selection |
| `backend/app/generation/` | Model calls, claim structure and citation validation |
| `backend/app/persistence/` | Accounts, conversation records and telemetry |
| `frontend/` | Worker chat and administrator workflows |
| `tests/` | Offline tests and development evaluation cases |
| `data/manuals/` | Synthetic PDFs and reviewed manifest |

## Project status

This is a local portfolio prototype with fictional manuals. Current deployment assumes one backend process and localhost password authentication. Production work would include company SSO, approved real manuals, multi-plant authorization, document updates, shared storage and load testing.

API keys, runtime databases and user histories are excluded from the repository. See the [implementation guide](docs/implementation.md) and [decision log](docs/decisions.md) for the detailed behavior.
