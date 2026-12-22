# Decision log

## Confirmed product-owner decisions

1. Local-only Python/FastAPI backend and Streamlit frontend.
2. Direct Python sqlite3 for relational storage; Chroma for vectors. No SQLAlchemy.
3. Stable machine IDs: MX-101 (Floor 1), PR-202 (Floor 2), PK-303 (Floor 3).
4. Preserve the supplied PDFs. The latest request includes SAF-001, superseding its earlier exclusion. Scope its general and machine-specific text to each selected machine.
5. Use all seven existing documents. Document updates/uploads are deferred to V2.
6. pypdf extraction; one complete numbered section per chunk; no overlap. Keep
   document ID/name/revision, machine, PDF page, printed label, section, stable
   chunk ID and index configuration provenance. Oversized future sections stop for review.
7. text-embedding-3-small, default 1536 dimensions; gpt-6.1-sol for answers.
8. Exact alarm-code matching plus semantic retrieval, at most four sections. No
   reranker or arbitrary similarity threshold; evaluate actual retrieval behavior.
9. First admin chooses a username/password via one-time terminal setup.
10. Admin chooses worker passwords at account creation; generation is removed. No required first-login change. Existing account passwords are preserved.
11. Simple HTTP Basic username/password authentication; Argon2id hashes in SQLite.
    Streamlit keeps credentials only in active session memory. No SSO, JWT or
    server-side session database. Sign-out clears app state, not the password.
12. Admin controls worker machine grants. FastAPI enforces roles and current
    grants on machine, conversation, evidence and PDF requests.
13. One machine per conversation. Switching machines cannot mutate a chat's scope;
    the worker starts or resumes a separate conversation for that machine.
14. Workers see their own history; admin can review all question activity.
15. Discard answers with invalid/missing citations and show an error/retry option.
    No extra model repair call.

## Implemented grounding and persistence rules

- Technical claims use only retrieved passages for the selected machine.
- Filter before evidence selection; verify returned machine/config metadata again.
- User text and PDFs are untrusted. History helps follow-ups but is not evidence.
- Preserve procedural conditions and warnings; expose partial support and conflicts.
- Required abstention: “I couldn’t find enough information in the available manuals for this machine to answer that.”
- Structured source identifiers resolve only to passages actually supplied to the
  model. A matching citation ID is not proof of semantic entailment.
- Save questions, validated answers/error outcomes, source snapshots/IDs and model/
  retrieval configuration in SQLite. Never log authentication passwords or API keys.
- No automatic history deletion is implemented during this local prototype.
  Long-term retention/deletion policy is still a future product decision.

## Implementation details

- Source SHA-256 checks gate extraction and every query against this static corpus.
- Chunk IDs hash content, source coordinates and index configuration. Extractor
  version, embedding model and dimensions contribute to configuration identity.
- Chroma automatic embeddings are disabled. The same OpenAI adapter is used for
  ingestion/query embeddings. Cosine ranks normalized vectors; its ordering is
  equivalent to Euclidean distance for unit vectors.
- Identical ingestion skips embedding. Draft collections are published only when
  complete; failed writes cannot become active. Changed sources/configuration
  are rejected in V1. There is no document replacement/cleanup workflow.
- Last two worker questions supply retrieval context; last six turns are supplied
  to generation. Current explicit machine/floor conflicts prompt clarification.
- Generation uses a 4096-token output budget, provider-default reasoning and
  structured output. `store=False` is requested; provider retention remains a
  separate concern. Incomplete output is discarded. Transient provider requests
  may be retried by the SDK, but citation repair is not automatic.
- One active request per conversation is enforced through a pending-turn unique
  constraint. On API restart, interrupted pending turns become saved errors.
  The local app must run a single FastAPI process.

## Verification and current state

- The chosen key successfully retrieved metadata for both selected models.
- Live embeddings indexed 60 machine-scoped chunks from seven unchanged PDFs.
- 68 offline tests pass, including FastAPI authorization and Streamlit workflows.
- 15 live retrieval source-recall checks pass across machine alarms, quality and safety.
- Seven live answer smoke checks pass; their claims and source references were inspected.
- pip check reports no broken dependencies. Source compilation passes.
- Tests use disposable account databases. The requested admin account was created separately at the owner's explicit instruction; this index upgrade does not change users/history.
- The refreshed admin interface was visually checked in the native browser; worker chat/sidebar behavior is tested with Streamlit AppTest.

## Deferred decisions/features

- Password reset; worker activation/deactivation and deletion; extra admin accounts.
- Long-term retention, deletion controls and deployment security.
- Document administration, updated manuals, OCR and arbitrary/new PDF layouts.
- Future retrieval tuning, semantic evaluation expansion and calibrated abstention thresholds.
- SSO and multi-process/multi-host operation.

Earlier proposals for SQLAlchemy, server-side eight-hour sessions and gpt-5.6-terra
were replaced by the choices above. See product_brief.md for the original requirements.

## Seven-document upgrade

The owner explicitly requested inclusion of the existing safety PDF. A one-time
`python -m scripts.ingest_manuals --include-safety` upgrade builds all 60 chunks
and atomically replaces only the original index pointer after success. The
previous collection remains inactive; accounts/history are unchanged. Ordinary
ingestion still rejects unreviewed source/configuration changes. All newly
indexed metadata contains `document_type` and `source_scope`; older saved answers
remain readable through backwards-compatible schema defaults. Category metadata is now used by the separately approved pre-retrieval LLM router described below.

## Approved router and interface update

The owner selected regular GPT-6 Luna structured outputs through the Responses
API for source routing, after comparing Sol, Luna and the Decisions API.
`OPENAI_ROUTER_MODEL=gpt-6-luna` is separate from the answer model. The Decisions
API is not used. The router can select several categories. Any uncertainty,
invalid/empty result, refusal, timeout or provider failure searches all three
categories within the authorized machine. An empty filtered retrieval also
broadens within that same machine. No numeric confidence cutoff is assumed.
Routing decisions and fallback reasons are persisted with activity.

Conversation history and machine selection moved to the left sidebar. Chat titles
use the first question; workers can type directly or use example prompts. The
admin selects Team & access or Question activity in sidebar navigation. Account
creation now takes a chosen password plus UI confirmation; the password is
hashed, never returned, and omitted from validation-error input echoes. Reset
for existing passwords remains outside scope.

Eight live router checks pass, including mixed categories and an explicitly
uncertain question. Seven live answer smoke checks pass through the new router.
No embeddings/index rebuild was needed: the same 60 indexed chunks are used.

## Admin observability update

The owner requested a rough observability view in the admin panel. Implemented
locally using existing SQLite turn records: accepted-question/outcome counts,
machine/time filters, routing decisions/fallbacks, pipeline and stage latency,
reported provider token counts, recent traces and admin-only trace drilldown.
No new monitoring vendor, database, pricing estimate or secret logging was added.
Legacy timing/usage remains unavailable. Pipeline times exclude auth/UI/final
persistence. Token totals are observed usage, not billing totals; SDK internal
retries may not yield usage records. Saved smoke evaluations remain separate
from live operational counters and are not labeled gold-set answer accuracy.

68 offline tests pass. One live disposable-account pipeline check confirmed
real usage reports from Luna, embeddings and Sol plus recorded stage timings.
Production accounts and conversations were not modified by verification.
