# Copyright 2025 Google LLC
# Licensed under the Apache License, Version 2.0 (the "License");

"""ADK BaseArtifactService interface implemented by ChannelFlow's FirestoreArtifactService."""

import abc
from typing import Optional

from google.genai import types


class BaseArtifactService(abc.ABC):
    """Base contract for pluggable ADK artifact persistence backends."""

    @abc.abstractmethod
    async def load_artifact(
        self,
        *,
        app_name: str,
        user_id: str,
        session_id: str,
        filename: str,
        version: Optional[int] = None,
    ) -> types.Part:
        """Loads a persisted artifact."""

    @abc.abstractmethod
    async def save_artifact(
        self,
        *,
        app_name: str,
        user_id: str,
        session_id: str,
        filename: str,
        artifact: types.Part,
    ) -> int:
        """Saves an artifact and returns its version number."""
