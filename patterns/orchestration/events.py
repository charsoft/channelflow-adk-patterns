"""Typed domain events choreographing ChannelFlow's 7-stage Python workflow.

Phase 1 pattern (custom event choreography):
- Events carry lightweight metadata & gs:// artifact URIs rather than raw binary blobs,
  keeping stage handoffs lean and container memory bounded.
- VisualsReady dispatches to multiple registered subscribers (PublisherAgent for
  simulated readiness, followed by optional RemotionAgent for motion rendering).
"""

from dataclasses import dataclass
from typing import Optional


class Event:
    """Base class for all workflow domain events."""


@dataclass
class NewVideoDetected(Event):
    """Fired when a new video is ingested via YouTube or manual upload."""
    video_id: str
    video_url: str
    video_title: str
    user_id: Optional[str] = None


@dataclass
class IngestedVideo(Event):
    """Fired when source video media is confirmed in GCS and ready for transcription."""
    video_id: str
    gcs_uri: str
    video_title: str
    user_id: Optional[str] = None


@dataclass
class TranscriptReady(Event):
    """Fired when word-timestamped transcript JSON has been stored in GCS."""
    video_id: str
    video_title: str
    transcript_gcs_uri: str


@dataclass
class ContentAnalysisComplete(Event):
    """Fired when Gemini structured analysis and Shorts alignment finish."""
    video_id: str
    video_title: str
    structured_data: dict


@dataclass
class CopyReady(Event):
    """Fired when multi-channel marketing copy has been persisted to Firestore."""
    video_id: str
    video_title: str


@dataclass
class VisualsReady(Event):
    """Fired when static thumbnails & quote cards are ready (parallel fan-out trigger)."""
    video_id: str
    video_title: str


@dataclass
class AnimatedVisualsReady(Event):
    """Fired when Remotion Cloud Run motion assets are persisted to GCS & Firestore."""
    video_id: str
    video_title: str
