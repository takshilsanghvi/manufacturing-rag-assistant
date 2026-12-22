"""Orchestrate retrieval, grounded generation and a persisted outcome per question."""

import re
from time import perf_counter

from backend.app.core.config import load_openai_settings
from backend.app.core.telemetry import provider_usage
from backend.app.generation.answers import AnswerGenerator, CitationError, MAX_OUTPUT_TOKENS, PROMPT_VERSION
from backend.app.generation.embeddings import OpenAIEmbedder, ProviderError
from backend.app.ingestion.chunks import CONFIG_ID
from backend.app.persistence.accounts import MACHINES
from backend.app.retrieval.index import IndexNotReady, ManualIndex
from backend.app.retrieval.search import Retriever, RetrievalIsolationError
from backend.app.retrieval.router import DOCUMENT_TYPES, RouteDecision, SourceRouter


def answer_question(app, conversation, question):
    started = perf_counter()
    timings = {}
    error_kind = None
    router = retriever = generator = embedder = None

    def timed(stage, operation):
        stage_started = perf_counter()
        try:
            return operation()
        finally:
            timings[stage] = round(timings.get(stage, 0) + (perf_counter() - stage_started) * 1000, 2)

    history_store = app.state.conversations
    machine_id = conversation["machine_id"]
    configuration = {"embedding_model": "text-embedding-3-small", "generation_model": "gpt-6.1-sol",
                     "index_config_id": CONFIG_ID, "retrieval": "exact-code+semantic-v1", "max_sections": 4,
                     "prompt_version": PROMPT_VERSION, "max_output_tokens": MAX_OUTPUT_TOKENS,
                     "history_turn_limit": 6, "retrieval_prior_question_limit": 2}
    turn_id = history_store.reserve_turn(conversation["id"], question, configuration)
    evidence, resources = [], []
    try:
        history = history_store.turns(conversation["id"])[-6:]
        machine = next(m for m in MACHINES if m["id"] == machine_id)
        mentioned = set(re.findall(r"\b(?:MX-101|PR-202|PK-303)\b", question.upper()))
        floors = set(int(n) for n in re.findall(r"\bfloor\s*([123])\b", question, re.I))
        if mentioned - {machine_id} or floors - {machine["floor"]}:
            # Resolve conflicting user context before retrieval; never switch a
            # conversation's machine based on text supplied by the frontend.
            answer = {"status": "clarification", "message": f"This conversation is for {machine_id} on Floor {machine['floor']}. Do you want to ask about this machine, or start a new conversation for another machine?",
                      "claims": [], "sources": [], "missing_information": []}
        else:
            retriever = getattr(app.state, "retriever", None)
            generator = getattr(app.state, "answer_generator", None)
            router = getattr(app.state, "source_router", None)
            if retriever is None or generator is None or router is None:
                provider_settings = load_openai_settings()
                configuration["embedding_model"] = provider_settings.embedding_model
                configuration["generation_model"] = provider_settings.generation_model
            if retriever is None:
                embedder = OpenAIEmbedder(provider_settings)
                resources.append(embedder)
                settings = app.state.settings
                index = ManualIndex(settings.chroma_path, app.state.accounts.database, settings.manuals_dir)
                retriever = Retriever(index, embedder)
            # Prior worker questions supply referents/error codes; previous
            # model prose is not turned into retrieval evidence.
            previous = [t["question"] for t in history if t["answer"]["status"] != "error"][-2:]
            retrieval_query = "\n".join([*previous, question])
            configuration["retrieval_query"] = retrieval_query
            if router is None:
                router = SourceRouter(provider_settings)
                resources.append(router)
            decision = timed("routing_ms", lambda: router.route(question, history))
            configuration["routing"] = decision.metadata()
            configuration["router_model"] = getattr(router, "model", "test-router")
            configuration["router_api"] = "responses"
            configuration["router_reasoning"] = "low"
            configuration["router_max_output_tokens"] = 1024
            evidence = timed("retrieval_ms", lambda: retriever.retrieve(machine_id, retrieval_query, document_types=decision.document_types))
            if not evidence and set(decision.document_types) != set(DOCUMENT_TYPES):
                decision = RouteDecision(DOCUMENT_TYPES, "empty_results")
                configuration["routing"] = decision.metadata()
                evidence = timed("retrieval_ms", lambda: retriever.retrieve(machine_id, retrieval_query, document_types=DOCUMENT_TYPES))
            if generator is None:
                generator = AnswerGenerator(provider_settings)
                resources.append(generator)
            answer = timed("generation_ms", lambda: generator.generate(machine_id, question, history, evidence)).model_dump()
    except CitationError:
        error_kind = "citation_validation"
        answer = history_store.error_answer("The answer failed citation validation and was discarded. Please retry.")
    except (ProviderError, IndexNotReady) as exc:
        error_kind = "provider_error" if isinstance(exc, ProviderError) else "index_not_ready"
        answer = history_store.error_answer(str(exc))
    except (ValueError, RetrievalIsolationError):
        error_kind = "source_or_configuration_validation"
        answer = history_store.error_answer("Configuration or source validation failed. Ask the administrator to check the local setup.")
    except Exception:
        error_kind = "unexpected_error"
        # Keep raw provider payloads and secrets out of activity and API errors.
        answer = history_store.error_answer("The request could not be completed. Please retry or ask the administrator.")
    finally:
        for resource in resources:
            try:
                resource.close()
            except Exception:
                pass  # Cleanup failures must not prevent saving the safe outcome.
    configuration["observability"] = {
        "version": 1, "total_ms": round((perf_counter() - started) * 1000, 2),
        "timings_ms": timings, "error_kind": error_kind,
        "retrieved_chunks": len(evidence), "cited_sources": len(answer["sources"]),
        "usage": {
            "router": provider_usage(router, executed="routing_ms" in timings),
            "embedding": provider_usage(embedder or getattr(retriever, "embedder", None), executed="retrieval_ms" in timings),
            "generation": provider_usage(generator, executed="generation_ms" in timings),
        },
    }
    history_store.finish_turn(turn_id, answer, evidence, configuration)
    return next(t for t in history_store.turns(conversation["id"]) if t["id"] == turn_id)
