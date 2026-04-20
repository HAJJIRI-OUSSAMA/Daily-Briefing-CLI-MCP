"""Briefing output models."""

from __future__ import annotations

from pydantic import BaseModel


class BriefingResult(BaseModel):
    city: str
    date: str
    timezone: str
    model: str
    tool_calls: int
    summary: str
