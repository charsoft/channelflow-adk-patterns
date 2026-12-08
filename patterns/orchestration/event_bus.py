"""Async EventBus with ContextVar pipeline root tracking and Firestore CAS locking.

Phase 1 pattern (custom Python orchestration, not an ADK Runner):
- Decouples multi-agent stages via typed domain events; subscriber handlers are
  awaited sequentially in registration order (internal rendering batches use
  asyncio.gather for concurrency).
- Tracks the root pipeline invocation per asyncio task using ContextVar so nested
  downstream events inherit the same lock without deadlocking.
- Claims a Firestore compare-and-set lock (claim_pipeline) at the root event so
  concurrent Cloud Run instances never duplicate work on the same video_id.
"""

from collections import defaultdict
from contextvars import ContextVar
from typing import Callable, DefaultDict, List, Type

from .events import Event

_pipeline_video: ContextVar[str | None] = ContextVar("pipeline_video", default=None)


class EventBus:
    def __init__(self):
        self.handlers: DefaultDict[Type[Event], List[Callable]] = defaultdict(list)
        self.active_videos: DefaultDict[str, int] = defaultdict(int)

    def subscribe(self, event_type: Type[Event], handler: Callable) -> None:
        self.handlers[event_type].append(handler)

    def is_video_active(self, video_id: str) -> bool:
        return self.active_videos.get(video_id, 0) > 0

    async def publish(self, event: Event, *, db=None, claim_fn=None) -> None:
        video_id = getattr(event, "video_id", None)
        is_root = bool(video_id and _pipeline_video.get() != video_id)
        ref = None

        if is_root and db is not None and claim_fn is not None:
            # Persist the busy flag across Cloud Run instances via compare-and-set.
            ref = db.collection("videos").document(video_id)
            if not await claim_fn(db, ref):
                return

        token = _pipeline_video.set(video_id)
        if video_id:
            self.active_videos[video_id] += 1
        try:
            await self._publish(event)
        finally:
            _pipeline_video.reset(token)
            if video_id:
                self.active_videos[video_id] -= 1
                if not self.active_videos[video_id]:
                    del self.active_videos[video_id]
            if ref is not None:
                await ref.update({"pipeline_running": False})

    async def _publish(self, event: Event) -> None:
        event_type = type(event)
        for handler in self.handlers.get(event_type, []):
            try:
                await handler(event)
            except Exception as exc:
                # Roadmap: replace with structured OpenTelemetry error span & DLQ dispatch.
                print(f"EventBus handler {handler.__name__} failed for {event_type.__name__}: {exc}")


event_bus = EventBus()
