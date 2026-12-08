"""Firestore concurrency guards and namespace-isolated asset cleanup.

Production pattern:
- claim_pipeline(): Firestore transactional compare-and-set (CAS) prevents two
  Cloud Run replicas from running the same video pipeline concurrently.
- checked_update(): Optimistic concurrency via last_update_time avoids lost updates.
- asset_prefixes() & referenced_assets(): Restricts GCS deletion strictly to the
  current video's namespaces (never touching shared brand or speaker assets).
"""

import re
from urllib.parse import unquote, urlparse

from fastapi import HTTPException
from google.api_core.exceptions import FailedPrecondition, NotFound
from google.cloud import firestore

VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
TERMINAL_STATUSES = {"published", "completed", "failed", "error", "deletion_failed", "replacement_failed"}
ACTIVE_ASSET_STATUSES = {"generating", "processing", "in_progress", "pending", "queued", "rendering"}


def require_idle(data: dict, event_bus, video_id: str) -> None:
    """Reject destructive lifecycle mutations while any pipeline or render stage is active."""
    status = data.get("status", "")
    if (
        data.get("pipeline_running")
        or data.get("active_video_requests", 0) > 0
        or (status not in TERMINAL_STATUSES and not status.endswith("_failed"))
        or event_bus.is_video_active(video_id)
    ):
        raise HTTPException(409, "Video is still processing. Wait for completion before mutating.")
    for key in ("animated_visuals_status", "batch_generation_status", "topic_visualization_status"):
        if data.get(key) in ACTIVE_ASSET_STATUSES:
            raise HTTPException(409, "Video assets are still generating. Please wait and retry.")


async def claim_pipeline(db: firestore.AsyncClient, ref) -> bool:
    """Atomically claim exclusive execution of a video's pipeline across Cloud Run instances."""

    @firestore.async_transactional
    async def _claim(transaction):
        doc = await ref.get(transaction=transaction)
        if not doc.exists:
            return False
        data = doc.to_dict()
        if data.get("pipeline_running") or data.get("status") in {
            "deleting",
            "replacing",
            "replacement_failed",
            "deletion_failed",
            "cancelling_replacement",
        }:
            return False
        transaction.update(ref, {"pipeline_running": True})
        return True

    return await _claim(db.transaction())


async def checked_update(db: firestore.AsyncClient, ref, doc, fields: dict):
    """Apply an optimistic-concurrency update guarded by the document's last_update_time."""
    try:
        return await ref.update(fields, option=db.write_option(last_update_time=doc.update_time))
    except (FailedPrecondition, NotFound):
        raise HTTPException(409, "Record changed during this operation. Refresh and try again.")


def asset_prefixes(video_id: str) -> tuple[str, ...]:
    """Allowlisted GCS prefixes owned exclusively by this video."""
    return (
        f"videos/{video_id}.",
        f"videos/{video_id}/",
        f"raw/4k/{video_id}.",
        f"raw/1080p/{video_id}.",
        f"raw/audio/{video_id}.",
        f"transcripts/{video_id}_",
        f"analyses/{video_id}_",
        f"images/{video_id}_",
        f"shorts/clip_{video_id}_",
        f"temp_audio/{video_id}_",
        f"animated/{video_id}/",
    )


def referenced_assets(value, bucket_name: str, video_id: str) -> set[str]:
    """Walk nested Firestore payloads and collect only GCS object paths owned by this video."""
    found: set[str] = set()
    if isinstance(value, dict):
        for child in value.values():
            found.update(referenced_assets(child, bucket_name, video_id))
    elif isinstance(value, list):
        for child in value:
            found.update(referenced_assets(child, bucket_name, video_id))
    elif isinstance(value, str):
        parsed = urlparse(value)
        name = None
        if parsed.scheme == "gs" and parsed.netloc == bucket_name:
            name = parsed.path.lstrip("/")
        elif (
            parsed.scheme == "https"
            and parsed.netloc == "storage.googleapis.com"
            and parsed.path.startswith(f"/{bucket_name}/")
        ):
            name = unquote(parsed.path[len(bucket_name) + 2 :])
        if name and name.startswith(asset_prefixes(video_id)):
            found.add(name)
    return found
