"""Routes for the approved login/account milestone; no chat placeholders."""

from fastapi import APIRouter, Depends, HTTPException

from backend.app.auth.dependencies import accounts_for, administrator, authorized_machine, current_user
from backend.app.auth.passwords import hash_password
from backend.app.persistence.accounts import AccountConflict, Accounts
from backend.app.schemas.accounts import CreateWorker, Machine, MachineGrants, PublicUser, WorkerCreated

router = APIRouter()


@router.get("/auth/me", response_model=PublicUser)
def me(user: dict = Depends(current_user)):
    return user


@router.get("/machines", response_model=list[Machine])
def machines(user: dict = Depends(current_user), accounts: Accounts = Depends(accounts_for)):
    return accounts.allowed_machines(user)


@router.get("/machines/{machine_id}", response_model=Machine)
def machine(machine: dict = Depends(authorized_machine)):
    return machine


@router.get("/admin/workers", response_model=list[PublicUser], dependencies=[Depends(administrator)])
def workers(accounts: Accounts = Depends(accounts_for)):
    return accounts.workers()


@router.post("/admin/workers", response_model=WorkerCreated, status_code=201,
             dependencies=[Depends(administrator)])
def create_worker(body: CreateWorker, accounts: Accounts = Depends(accounts_for)):
    try:
        user = accounts.create(body.username, hash_password(body.password.get_secret_value()), machine_ids=body.machine_ids)
    except AccountConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"user": user}


@router.put("/admin/workers/{worker_id}/machines", response_model=MachineGrants,
            dependencies=[Depends(administrator)])
def grant_machines(worker_id: str, body: MachineGrants, accounts: Accounts = Depends(accounts_for)):
    if not accounts.replace_grants(worker_id, body.machine_ids):
        raise HTTPException(404, "Worker not found.")
    return body


@router.get("/admin/workers/{worker_id}/machines", response_model=MachineGrants,
            dependencies=[Depends(administrator)])
def get_grants(worker_id: str, accounts: Accounts = Depends(accounts_for)):
    worker = next((user for user in accounts.workers() if user["id"] == worker_id), None)
    if worker is None:
        raise HTTPException(404, "Worker not found.")
    return {"machine_ids": [machine["id"] for machine in accounts.allowed_machines(worker)]}
