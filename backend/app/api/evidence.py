"""Authenticated, machine-scoped passage preview for testing retrieval."""

from fastapi import APIRouter, Depends, HTTPException, Request

from backend.app.auth.dependencies import authorized_machine
from backend.app.core.config import load_openai_settings
from backend.app.generation.embeddings import OpenAIEmbedder, ProviderError
from backend.app.persistence.database import Database
from backend.app.retrieval.index import IndexNotReady, ManualIndex
from backend.app.retrieval.search import Retriever, RetrievalIsolationError
from backend.app.schemas.evidence import EvidenceQuestion, EvidenceResponse

router = APIRouter()


def retriever_for(request: Request):
    # Tests may inject a fake service. Real requests use the same embedder/config
    # as ingestion; construction is deferred until after machine authorization.
    if getattr(request.app.state, "retriever", None) is not None:
        yield request.app.state.retriever
        return
    settings = request.app.state.settings
    try:
        provider = OpenAIEmbedder(load_openai_settings())
    except ValueError as exc:
        raise HTTPException(503, str(exc)) from None
    try:
        index = ManualIndex(settings.chroma_path, Database(settings.sqlite_path), settings.manuals_dir)
        yield Retriever(index, provider)
    finally:
        provider.close()


@router.post("/machines/{machine_id}/evidence", response_model=EvidenceResponse)
def evidence(body: EvidenceQuestion, machine: dict = Depends(authorized_machine),
             retriever: Retriever = Depends(retriever_for)):
    try:
        passages = retriever.retrieve(machine["id"], body.question)
    except (IndexNotReady, ProviderError) as exc:
        raise HTTPException(503, str(exc)) from None
    except RetrievalIsolationError:
        raise HTTPException(503, "Source isolation validation failed; no passages were returned.") from None
    except ValueError:
        raise HTTPException(503, "Manual source/index validation failed. Review the fixed V1 corpus.") from None
    return {"machine_id": machine["id"], "passages": passages}
