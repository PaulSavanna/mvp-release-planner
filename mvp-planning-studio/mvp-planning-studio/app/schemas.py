from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class IdeaPayload(BaseModel):
    idea: str = Field(min_length=10, max_length=500)


class EntityDefinition(BaseModel):
    name: str = Field(min_length=2, max_length=50)
    fields: list[str] = Field(min_length=2, max_length=8)


class EndpointDefinition(BaseModel):
    method: Literal["GET", "POST", "PATCH", "PUT", "DELETE"]
    path: str = Field(min_length=2, max_length=120)
    description: str = Field(min_length=8, max_length=140)


class PlanResult(BaseModel):
    summary: str = Field(min_length=20, max_length=320)
    product_type: str = Field(min_length=3, max_length=40)
    personas: list[str] = Field(min_length=2, max_length=5)
    scope_now: list[str] = Field(min_length=3, max_length=6)
    scope_later: list[str] = Field(min_length=2, max_length=5)
    entities: list[EntityDefinition] = Field(min_length=2, max_length=5)
    endpoints: list[EndpointDefinition] = Field(min_length=2, max_length=6)
    success_metrics: list[str] = Field(min_length=3, max_length=6)
    risks: list[str] = Field(min_length=3, max_length=6)
    release_plan: list[str] = Field(min_length=3, max_length=4)


class GenerationMeta(BaseModel):
    engine: Literal["deterministic", "provider"]
    provider_attempted: bool = False
    fallback_reason: str | None = None
    fallback_message: str | None = None


class GenerationRecord(BaseModel):
    id: int
    idea: str = Field(min_length=10, max_length=500)
    meta: GenerationMeta
    result: PlanResult
    created_at: datetime | None = None


class GenerationHistoryResponse(BaseModel):
    items: list[GenerationRecord]
