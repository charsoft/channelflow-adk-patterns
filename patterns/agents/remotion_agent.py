"""Stage 06 — RemotionAgent (Multi-Subscriber Handoff & Cloud Run Microservice Delegation).

Phase 1 patterns demonstrated:
1. Multi-subscriber event handoff: subscribes to VisualsReady alongside PublisherAgent
   (dispatched sequentially by EventBus) so heavy video rendering stays decoupled from
   core visual generation.
2. Microservice tool offloading: delegates CPU-intensive React/Remotion video rendering
   to a separately scaled Cloud Run service with an upfront health check.
3. Concurrent rendering & partial-failure resilience: uses asyncio.gather(..., return_exceptions=True)
   for concurrent quote-card renders so one failed render does not discard the rest.
"""

import asyncio
import os
from datetime import datetime, timezone

from google.cloud import firestore

from ..orchestration.event_bus import event_bus
from ..orchestration.events import AnimatedVisualsReady, VisualsReady


class RemotionAgent:
    """Renders animated quote cards, topic B-roll, and kinetic typography via Cloud Run."""

    def __init__(self, *, db: firestore.AsyncClient, bucket, renderer_factory):
        self.db = db
        self.bucket = bucket
        self.renderer = None
        self.enabled = False

        if os.getenv("REMOTION_SERVICE_URL", ""):
            self.renderer = renderer_factory(bucket)
            self.enabled = True
            # Subscribes to VisualsReady in parallel with PublisherAgent
            event_bus.subscribe(VisualsReady, self.handle_visuals_ready)

    @staticmethod
    def _sanitize_text(text: str, max_words: int) -> str:
        words = (text or "").split()
        return " ".join(words[:max_words])

    async def handle_visuals_ready(self, event: VisualsReady) -> None:
        if not self.enabled or not self.renderer:
            return

        if not await self.renderer.check_health():
            return

        video_doc_ref = self.db.collection("videos").document(event.video_id)

        try:
            doc = await video_doc_ref.get()
            if not doc.exists:
                return
            video_data = doc.to_dict() or {}

            await video_doc_ref.update(
                {
                    "animated_visuals_status": "generating",
                    "animated_visuals_started_at": datetime.now(timezone.utc).isoformat(),
                }
            )

            structured_data = video_data.get("structured_data", {})
            animated_visuals = video_data.get("animated_visuals", {})

            # Pick first generated thumbnail as an optional motion background
            thumbnails = video_data.get("generated_thumbnails", [])
            bg_url = thumbnails[0].get("image_url") if thumbnails else None

            # 1. Parallel quote card renders (partial-failure safe)
            quotes = structured_data.get("meaningful_quotes", [])
            if quotes:
                tasks = [
                    self.renderer.render_animated_quote(
                        video_id=event.video_id,
                        quote=self._sanitize_text(q, 25),
                        author="",
                        background_image=bg_url,
                        index=i,
                        vertical=True,
                        width=1080,
                        height=1350,
                    )
                    for i, q in enumerate(quotes[:3])
                ]
                results = await asyncio.gather(*tasks, return_exceptions=True)
                animated_visuals["quote_cards"] = [r for r in results if isinstance(r, dict)]

            # 2. Topic visualization B-roll (16:9)
            themes = structured_data.get("key_themes", [])
            if themes:
                try:
                    animated_visuals["topic_visualization"] = await self.renderer.render_topic_visualization(
                        video_id=event.video_id,
                        themes=[self._sanitize_text(t, 3) for t in themes[:4]],
                        topic_brand=video_data.get("topic_brand", "default"),
                        background_image=bg_url,
                        index=0,
                        vertical=False,
                        width=1920,
                        height=1080,
                    )
                except Exception:
                    pass

            # 3. Kinetic typography (16:9)
            bullets = structured_data.get("bullet_summary", [])
            if bullets:
                try:
                    animated_visuals["kinetic_typography"] = await self.renderer.render_kinetic_typography(
                        video_id=event.video_id,
                        bullets=[self._sanitize_text(b, 12) for b in bullets[:4]],
                        title="Key Takeaways",
                        index=0,
                        vertical=False,
                        width=1920,
                        height=1080,
                    )
                except Exception:
                    pass

            await video_doc_ref.update(
                {
                    "animated_visuals": animated_visuals,
                    "animated_visuals_status": "completed",
                    "animated_visuals_completed_at": datetime.now(timezone.utc).isoformat(),
                }
            )

            await event_bus.publish(
                AnimatedVisualsReady(video_id=event.video_id, video_title=event.video_title)
            )
        except Exception as exc:
            await video_doc_ref.update(
                {"animated_visuals_status": "failed", "animated_visuals_error": str(exc)}
            )
