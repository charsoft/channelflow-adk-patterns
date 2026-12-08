"""Firestore-backed implementation of Google ADK's BaseArtifactService.

Production pattern:
- Persists lightweight session-scoped ADK Part artifacts in Firestore subcollections,
  while heavy media binaries (videos, transcripts, thumbnails, MP4 clips) are offloaded
  to Cloud Storage (GCS) and referenced via gs:// URIs.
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
