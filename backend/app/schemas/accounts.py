"""Explicit public API contracts. Roles and password hashes are never writable."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

MachineID = Literal["MX-101", "PR-202", "PK-303"]


class PublicUser(BaseModel):
    id: str
    username: str
    role: Literal["admin", "worker"]


class Machine(BaseModel):
    id: MachineID
    name: str
    floor: int


class MachineGrants(BaseModel):
    model_config = ConfigDict(extra="forbid")
    machine_ids: list[MachineID] = Field(default_factory=list, max_length=3)


class CreateWorker(MachineGrants):
    username: str = Field(pattern=r"^[a-zA-Z0-9_.-]{3,64}$")
    password: SecretStr = Field(min_length=1, max_length=1024)

    @field_validator("password")
    @classmethod
    def ascii_password(cls, value):
        if not value.get_secret_value().isascii():
            raise ValueError("Use ASCII characters for this prototype's password.")
        return value


class WorkerCreated(BaseModel):
    user: PublicUser


class Health(BaseModel):
    status: Literal["ok"] = "ok"
