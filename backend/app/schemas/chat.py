"""Typed conversation, model-draft and validated-answer contracts."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

from backend.app.schemas.accounts import MachineID
from backend.app.schemas.evidence import EvidencePassage

ABSTENTION = "I couldn’t find enough information in the available manuals for this machine to answer that."


class NewConversation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    machine_id: MachineID


class Conversation(BaseModel):
    id: str
    user_id: str
    machine_id: MachineID
    created_at: str
    title: str | None = None


class ClaimDraft(BaseModel):
    text: str
    source_ids: list[str]


class AnswerDraft(BaseModel):
    status: Literal["answered", "partial", "abstained", "clarification", "conflict"]
    claims: list[ClaimDraft]
    missing_information: list[str]
    clarifying_question: str | None


class CitedSource(EvidencePassage):
    citation_id: str


class Answer(BaseModel):
    status: Literal["answered", "partial", "abstained", "clarification", "conflict", "error"]
    message: str
    claims: list[ClaimDraft]
    sources: list[CitedSource]
    missing_information: list[str]


class Turn(BaseModel):
    id: int
    conversation_id: str
    question: str
    created_at: str
    answer: Answer


class ConversationDetail(Conversation):
    turns: list[Turn]


class Activity(Turn):
    username: str
    machine_id: MachineID
    configuration: dict
    retrieved_chunk_ids: list[str]
