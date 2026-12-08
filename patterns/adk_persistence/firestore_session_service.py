"""Standalone Firestore session adapter modeled on Google ADK's SessionService concept.

Mapping note:
- Demonstrates how session state can be persisted in async Cloud Firestore under
  users/{user_id}/{app_name}/{session_id} for stateless Cloud Run containers.
- In Phase 1 (ChannelFlow), active pipeline stages write operational state directly
  to Firestore; for native ADK artifact/session wiring on Vertex AI Agent Engine,
  see phase2_adk_agent_engine/agent_engine_app.py.
"""

import uuid
from typing import Any, Optional

from google.cloud import firestore
from pydantic import BaseModel, Field

from .base_session_service import BaseSessionService


class Session(BaseModel):
    id: str
    app_name: str
    user_id: str
    state: dict[str, Any] = Field(default_factory=dict)


class FirestoreSessionService(BaseSessionService):
    """Stores ADK agent session state in Google Cloud Firestore."""

    def __init__(self, db: Optional[firestore.AsyncClient] = None):
        self.db = db or firestore.AsyncClient()

    def _get_collection(self, app_name: str, user_id: str) -> firestore.AsyncCollectionReference:
        return self.db.collection("users").document(user_id).collection(app_name)

    async def create_session(
        self,
        *,
        app_name: str,
        user_id: str,
        state: Optional[dict[str, Any]] = None,
        session_id: Optional[str] = None,
    ) -> Session:
        session_id = session_id or str(uuid.uuid4())
        session = Session(
            id=session_id,
            app_name=app_name,
            user_id=user_id,
            state=state or {},
        )
        collection = self._get_collection(app_name, user_id)
        await collection.document(session_id).set(session.model_dump(exclude_none=True))
        return session

    async def get_session(
        self,
        *,
        app_name: str,
        user_id: str,
        session_id: str,
    ) -> Optional[Session]:
        collection = self._get_collection(app_name, user_id)
        doc = await collection.document(session_id).get()
        if not doc.exists:
            return None
        return Session(**doc.to_dict())

    async def update_session(self, session: Session) -> None:
        collection = self._get_collection(session.app_name, session.user_id)
        await collection.document(session.id).update(
            session.model_dump(exclude={"id", "app_name", "user_id"}, exclude_none=True)
        )
