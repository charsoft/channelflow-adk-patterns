"""Standalone Firestore artifact adapter modeled on Google ADK's ArtifactService concept.

Mapping note:
- Illustrates persisting small inline Part blobs in Firestore subcollections (note:
  save_artifact returns a placeholder version number and is not a production versioned
  ADK adapter). Heavy media binaries in ChannelFlow are stored in Cloud Storage (GCS).
- For native google-adk GcsArtifactService wiring, see phase2_adk_agent_engine/agent_engine_app.py.
"""

from typing import Optional

from google.cloud import firestore
from google.genai.types import Part

from .base_artifact_service import BaseArtifactService


class FirestoreArtifactService(BaseArtifactService):
    """Stores lightweight ADK artifacts under users/{user_id}/{app_name}/{session_id}/artifacts."""

    def __init__(self, db: Optional[firestore.AsyncClient] = None):
        self.db = db or firestore.AsyncClient()

    def _get_collection(
        self, app_name: str, user_id: str, session_id: str
    ) -> firestore.AsyncCollectionReference:
        return (
            self.db.collection("users")
            .document(user_id)
            .collection(app_name)
            .document(session_id)
            .collection("artifacts")
        )

    async def save_artifact(
        self,
        *,
        app_name: str,
        user_id: str,
        session_id: str,
        filename: str,
        artifact: Part,
    ) -> int:
        collection = self._get_collection(app_name, user_id, session_id)
        doc_ref = collection.document(filename)
        await doc_ref.set(
            {
                "filename": filename,
                "blob": artifact.inline_data.blob,
                "mime_type": artifact.inline_data.mime_type,
                "timestamp": firestore.SERVER_TIMESTAMP,
            }
        )
        return 1

    async def load_artifact(
        self,
        *,
        app_name: str,
        user_id: str,
        session_id: str,
        filename: str,
        version: Optional[int] = None,
    ) -> Part:
        collection = self._get_collection(app_name, user_id, session_id)
        doc = await collection.document(filename).get()
        if not doc.exists:
            raise FileNotFoundError(f"Artifact '{filename}' not found.")

        data = doc.to_dict()
        return Part.from_blob(blob=data["blob"], mime_type=data["mime_type"])
