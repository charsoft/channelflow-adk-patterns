# Copyright 2025 Google LLC
# Licensed under the Apache License, Version 2.0

from typing import Literal

from pydantic import BaseModel


class Feedback(BaseModel):
    """Structured user or evaluator feedback payload for Agent Engine telemetry."""

    score: int | float
    text: str | None = ""
    invocation_id: str
    log_type: Literal["feedback"] = "feedback"
    service_name: Literal["youtube-thumbnail-agent"] = "youtube-thumbnail-agent"
    user_id: str = ""
