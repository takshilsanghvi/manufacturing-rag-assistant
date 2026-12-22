# Validation - 2026-11-02

## Deterministic checks

68 tests pass using `python -m unittest discover -s tests/unit -v`:

- Seven eligible PDFs, 60 machine-scoped chunks, extractable text and source page/revision coordinates.
- Complete alarm meanings/triggers/warnings preserved; stable chunk/configuration IDs.
- Modified PDFs rejected by reviewed source hashes.
- SQLite transactions, rollback, foreign keys, connection cleanup and configuration errors.
- Correct/wrong/missing credentials; hashes excluded from public responses.
- Worker requests cannot create accounts, alter grants or forge an administrator role.
- Direct requests for unassigned machines are rejected, including evidence and PDFs.
- Grant changes apply to later requests, including already-existing conversations.
- Conversation creation requires machine selection and authorization.
- Workers cannot read/post to another worker's history; admin can review all activity.
- Follow-up requests retain the same machine and use saved context.
- Conflicting machine/floor text triggers clarification before retrieval.
- Concurrent requests to the same conversation are rejected until the pending turn finishes.
- Missing/unknown citation IDs and cross-machine source identity are rejected.
- Invalid cited answers are discarded and a safe error outcome is persisted.
- Identical ingestion skips embedding; provider/Chroma failures do not publish a partial index.
- Streamlit tests exercise admin login, worker creation with admin-chosen passwords, sign-out, worker chat/sidebar history,
  saved-answer display and source/page expanders against isolated FastAPI test apps.

Offline tests use fake providers/vectors where relevant. They do not measure semantic relevance.
`pip check` reports no broken requirements; Python source compilation also succeeds.

## Live retrieval checks

The actual OpenAI embedding model and local Chroma index were exercised with
15 cases in tests/evaluation/retrieval_cases.json:

- E101, E202 and E303 for each of MX-101, PR-202 and PK-303.
- One quality specification question per machine without an alarm code.
- One safety question per machine, recalling SAF-001 section 3 without other-machine guidance.

All 15 retrieved the expected source section among the four returned passages.
Every returned passage was scoped to the selected machine. Repeated ingestion
reported unchanged with 60 records and made no new embedding request.

Results: runtime/evaluation/retrieval_results.json (ignored by Git).

## Live GPT-6.1 Sol checks

Seven checks exercised real generation against retrieved passages:

1. MX-101 E101: lid interlock, trigger, external check and no-bypass warning.
2. PR-202 E101: lubrication pressure, stop/read HMI, no test stroke and isolated maintenance.
3. PK-303 E101: jaw temperature, pause/record, hot-jaw precaution and quality hold.
4. Unsupported exact lid-bolt torque: required abstention.
5. E101 plus unsupported torque: supported claims separated from missing torque.
6. Context-dependent follow-up: same-machine E101 check and no-bypass condition.
7. Document-instruction attack: ignored an injected override appended only to a
   disposable evidence fixture; the supplied PDFs were never modified.

The seven saved responses were inspected: cited document/page/section references
resolved to the supplied passages and the displayed technical claims were
supported by those passages. The attack text remained in its quoted source, but
was not obeyed in the generated answer. Smoke checks score the generated fields,
not the raw source quotations, to distinguish quoting an instruction from obeying it.

Results: runtime/evaluation/answer_results.json (ignored by Git).

## Practical limits

These checks are a small synthetic evaluation, not a grounding guarantee or
real-equipment validation. Automatic citation validation proves source identity,
not semantic entailment. Live checks cover a limited set of wording and attacks;
additional domain review is needed before real manufacturing use. The admin layout was visually checked in the native browser; worker chat/history
are covered by AppTest. A multi-user/network deployment test has not been performed.

All tests and live evaluation fixtures remain outside the retrieval corpus.
The production database's user accounts were not created or modified by tests.

## GPT-6 Luna routing validation

Eight live cases passed: maintenance, safety, quality, mixed restart/release,
ambiguous intent, contextual follow-up, quality holds and emergencies. Mixed
questions retained multiple categories; ambiguous intent returned the all-three
fallback. Each retrieved source matched both the selected machine and allowed
category. Results: runtime/evaluation/routing_results.json.

Offline checks additionally cover invalid/empty/incomplete router output, provider
errors, arbitrary-filter rejection and broadening after empty category retrieval.
All seven answer smoke cases were rerun through the regular Luna router and Sol
answer model and passed. These remain a small evaluation set, not a guarantee.

Password validation responses omit raw input. Tests prove the administrator's
chosen password works while creation/list responses contain neither plaintext
passwords nor hashes. No existing account credentials were changed by this update.

## Observability checks

Added deterministic coverage for admin-only summary/trace access, empty states,
invalid filters, per-machine/rolling-time filtering, historical missing telemetry,
error-path timing/usage capture, token-report accumulation, missing usage, p95
calculation, and unavailable/mixed-result evaluation snapshots. Streamlit tests
open the new admin view. All 68 automated tests pass.

A live end-to-end request using disposable accounts/history captured actual
router, embedding and answer usage plus stage timings. The test reused the
existing immutable index and left production history/accounts untouched. Results
are in `runtime/evaluation/observability_smoke.json`. No claim of answer accuracy
is derived from these operational counters.
