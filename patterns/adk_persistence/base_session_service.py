# Copyright 2025 Google LLC
# Licensed under the Apache License, Version 2.0 (the "License");

"""ADK BaseSessionService interface implemented by ChannelFlow's FirestoreSessionService."""

import abc
from typing import Any, Optional


class BaseSessionService(abc.ABC):
    """Base contract for pluggable ADK session persistence backends."""

    @abc.abstractmethod
    async def create_session(
        self,
        *,
        app_name: str,
        user_id: str,
        state: Optional[dict[str, Any]] = None,
        session_id: Optional[str] = None,
    ):
        """Creates a new session."""

    @abc.abstractmethod
    async def get_session(
        self,
        *,
        app_name: str,
        user_id: str,
        session_id: str,
    ):
        """Gets an existing session."""
