"""Source preview contract; this is evidence, not an LLM-generated answer."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.app.schemas.accounts import MachineID


class EvidenceQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=2000)

    @field_validator("question")
    @classmethod
    def require_nonblank(cls, value):
        if not value.strip():
            raise ValueError("Enter a question.")
        return value


class SourceMetadata(BaseModel):
    document_id: str
    filename: str
    machine_id: MachineID
    version: str
    pdf_page_number: int
    printed_page_label: str
    section_heading: str
    index_config_id: str
    embedding_model: str
    embedding_dimensions: int
    chunk_strategy: str
    # Defaults allow historical saved answers from the original index to load.
    # Every newly ingested chunk supplies both fields explicitly.
    document_type: Literal["safety", "maintenance", "quality"] | None = None
    source_scope: Literal["machine", "shared_machine_projection"] = "machine"


class EvidencePassage(BaseModel):
    chunk_id: str
    passage: str
    metadata: SourceMetadata
    retrieval_method: Literal["exact_code", "semantic"]


class EvidenceResponse(BaseModel):
    machine_id: MachineID
    passages: list[EvidencePassage]
