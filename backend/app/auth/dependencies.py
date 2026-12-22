"""Backend authorization: client-supplied roles and grants are never trusted."""

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from backend.app.auth.passwords import verify_password
from backend.app.persistence.accounts import Accounts

basic = HTTPBasic(auto_error=False)


def accounts_for(request: Request) -> Accounts:
    return request.app.state.accounts


def current_user(credentials: HTTPBasicCredentials | None = Depends(basic),
                 accounts: Accounts = Depends(accounts_for)) -> dict:
    user = accounts.find_user(credentials.username) if credentials else None
    if not credentials or not verify_password(credentials.password, user["password_hash"] if user else None):
        raise HTTPException(401, "Invalid username or password.", headers={"WWW-Authenticate": "Basic"})
    # Deliberately return no hash to downstream route handlers.
    return {key: user[key] for key in ("id", "username", "role")}


def administrator(user: dict = Depends(current_user)) -> dict:
    if user["role"] != "admin":
        raise HTTPException(403, "Administrator access required.")
    return user


def authorized_machine(machine_id: str, user: dict = Depends(current_user),
                       accounts: Accounts = Depends(accounts_for)) -> dict:
    # This dependency must also protect future chat, source and PDF endpoints.
    for machine in accounts.allowed_machines(user):
        if machine["id"] == machine_id:
            return machine
    raise HTTPException(403, "You do not have access to that machine.")
