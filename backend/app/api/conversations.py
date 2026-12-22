"""Conversation ownership, current machine grants and administrator activity."""

import hashlib
import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse

from backend.app.auth.dependencies import accounts_for, administrator, authorized_machine, current_user
from backend.app.generation.chat import answer_question
from backend.app.persistence.accounts import Accounts
from backend.app.persistence.conversations import ConversationBusy
from backend.app.schemas.chat import Activity, Conversation, ConversationDetail, NewConversation, Turn
from backend.app.schemas.evidence import EvidenceQuestion

router = APIRouter()


def require_machine_access(user, machine_id, accounts):
    if machine_id not in {m["id"] for m in accounts.allowed_machines(user)}:
        raise HTTPException(403, "You do not have access to that machine.")


def owned_conversation(conversation_id: str, request: Request, user: dict = Depends(current_user),
                       accounts: Accounts = Depends(accounts_for)):
    conversation = request.app.state.conversations.get(conversation_id)
    # Return the same result for unknown IDs and someone else's conversation.
    if not conversation or (user["role"] != "admin" and conversation["user_id"] != user["id"]):
        raise HTTPException(404, "Conversation not found.")
    require_machine_access(user, conversation["machine_id"], accounts)
    return conversation


@router.post("/conversations", response_model=Conversation, status_code=201)
def create(body: NewConversation, request: Request, user: dict = Depends(current_user),
           accounts: Accounts = Depends(accounts_for)):
    require_machine_access(user, body.machine_id, accounts)
    return request.app.state.conversations.create(user["id"], body.machine_id)


@router.get("/conversations", response_model=list[Conversation])
def list_conversations(request: Request, machine_id: str, user: dict = Depends(current_user),
                       accounts: Accounts = Depends(accounts_for)):
    require_machine_access(user, machine_id, accounts)
    return request.app.state.conversations.list_for(user["id"], machine_id)


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
def detail(request: Request, conversation: dict = Depends(owned_conversation)):
    return {**conversation, "turns": request.app.state.conversations.turns(conversation["id"])}


@router.post("/conversations/{conversation_id}/questions", response_model=Turn)
def ask(body: EvidenceQuestion, request: Request, conversation: dict = Depends(owned_conversation),
        user: dict = Depends(current_user)):
    # Administrators may review others' queries but never post as that worker.
    if conversation["user_id"] != user["id"]:
        raise HTTPException(403, "You can only post to your own conversations.")
    try:
        return answer_question(request.app, conversation, body.question)
    except ConversationBusy as exc:
        raise HTTPException(409, str(exc)) from None


@router.get("/admin/activity", response_model=list[Activity], dependencies=[Depends(administrator)])
def activity(request: Request, limit: int = Query(100, ge=1, le=100), offset: int = Query(0, ge=0)):
    return request.app.state.conversations.activity(limit, offset)


@router.get("/machines/{machine_id}/manuals/{document_id}")
def manual(document_id: str, request: Request, machine: dict = Depends(authorized_machine)):
    folder = request.app.state.settings.manuals_dir
    manifest = json.loads((folder / "manifest.json").read_text())
    source = next((s for s in manifest["documents"] if s["eligible_for_v1"]
                   and s["document_id"] == document_id and s["machine_id"] == machine["id"]), None)
    if source is None:
        raise HTTPException(404, "Manual not found for this machine.")
    path = folder / source["filename"]
    if path.parent.resolve() != folder.resolve() or hashlib.sha256(path.read_bytes()).hexdigest() != source["sha256"]:
        raise HTTPException(503, "The manual changed since inspection; review is required.")
    return FileResponse(path, media_type="application/pdf", filename=source["filename"])
