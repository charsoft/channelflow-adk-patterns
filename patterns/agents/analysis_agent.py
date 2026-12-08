"""Stage 03 — AnalysisAgent (Representative Gemini Extraction & Grounding Agent).

Production patterns demonstrated:
1. Stage-level idempotency: skips Gemini execution if Firestore already holds analysis,
   forwarding the downstream event cleanly so users can replay later stages cheaply.
2. Artifact offloading: reads heavy transcript JSON from GCS and archives full analysis
   JSON back to GCS, keeping event payloads lightweight.
3. Deterministic LLM grounding: aligns LLM-suggested Shorts snippets against exact
   Google Cloud Speech-to-Text word segments (_align_shorts_candidates) instead of
   trusting raw LLM timestamps.
"""

import asyncio
import difflib
import json
import re

from google import genai
from google.cloud import firestore, storage

from ..orchestration.event_bus import event_bus
from ..orchestration.events import ContentAnalysisComplete, TranscriptReady


class AnalysisAgent:
    """Extracts themes, quotes, bullet summaries, and timestamp-grounded Shorts candidates."""

    def __init__(self, *, client: genai.Client, db: firestore.AsyncClient, bucket_name: str, model_name: str):
        self.client = client
        self.db = db
        self.model = model_name
        self.storage_client = storage.Client()
        self.bucket_name = bucket_name
        event_bus.subscribe(TranscriptReady, self.handle_transcript_ready)

    async def _update_status(self, doc_ref, status: str, message: str, extra_data: dict | None = None):
        update = {"status": status, "status_message": message}
        if extra_data:
            update.update(extra_data)
        await doc_ref.update(update)

    async def handle_transcript_ready(self, event: TranscriptReady):
        video_doc_ref = self.db.collection("videos").document(event.video_id)

        try:
            await self._update_status(video_doc_ref, "analyzing", "Starting content analysis.")
            doc = await video_doc_ref.get()
            video_data = doc.to_dict() or {}

            # 1. Idempotency check: skip re-running Gemini if this stage already succeeded
            if video_data.get("status") in {"analyzed", "copy_generated", "visuals_generated", "published"}:
                await event_bus.publish(
                    ContentAnalysisComplete(
                        video_id=event.video_id,
                        video_title=event.video_title,
                        structured_data=video_data.get("structured_data", {}),
                    )
                )
                return

            # 2. Load full word-timestamped transcript from GCS
            transcript_gcs_uri = video_data.get("transcript_gcs_uri")
            if not transcript_gcs_uri:
                raise ValueError("Transcript GCS URI not found in Firestore document.")

            bucket = self.storage_client.bucket(self.bucket_name)
            blob = bucket.blob(transcript_gcs_uri.replace(f"gs://{self.bucket_name}/", ""))
            transcript_data = json.loads(await asyncio.to_thread(blob.download_as_text))

            # 3. Run Gemini structured analysis
            await self._update_status(video_doc_ref, "analyzing", "Generating insights with Gemini...")
            prompt = self._build_prompt(transcript_data)
            response = self.client.models.generate_content(model=self.model, contents=prompt)

            raw_text = (response.text or "").strip()
            if raw_text.startswith("```json"):
                raw_text = raw_text[7:]
            if raw_text.endswith("```"):
                raw_text = raw_text[:-3]
            analysis_results = json.loads(raw_text.strip())

            # 4. Archive raw analysis artifact in GCS
            analysis_path_gcs = f"analyses/{event.video_id}_analysis.json"
            await asyncio.to_thread(
                bucket.blob(analysis_path_gcs).upload_from_string,
                json.dumps(analysis_results, indent=2),
                "application/json",
            )

            # 5. Deterministically ground Shorts timestamps against Speech-to-Text segments
            aligned_results = await asyncio.to_thread(
                self._align_shorts_candidates, analysis_results, transcript_data
            )

            await video_doc_ref.update(
                {
                    "analysis_gcs_uri": f"gs://{self.bucket_name}/{analysis_path_gcs}",
                    "structured_data": aligned_results,
                    "status": "analyzed",
                    "status_message": "Analysis complete. Content insights created.",
                }
            )

            # 6. Emit typed event for downstream CopywriterAgent
            await event_bus.publish(
                ContentAnalysisComplete(
                    video_id=event.video_id,
                    video_title=event.video_title,
                    structured_data=aligned_results,
                )
            )
        except Exception as exc:
            await self._update_status(
                video_doc_ref, "analyzing_failed", "Failed to analyze content.", {"error": str(exc)}
            )

    def _build_prompt(self, transcript_data: dict) -> str:
        full_transcript = transcript_data.get("full_transcript", "")
        return (
            "Analyze the video transcript and return JSON with keys: "
            "key_themes (3-5 items, max 3 words each), summary, bullet_summary "
            "(4-5 items, max 12 words each), meaningful_quotes (2-4 quotes), "
            "call_to_action, and shorts_candidates (suggested_title, start_time, "
            f"end_time, reason, transcript_snippet).\n\nTranscript:\n{full_transcript}"
        )

    @staticmethod
    def _align_shorts_candidates(analysis_results: dict, transcript_data: dict) -> dict:
        """Align each LLM-proposed quote snippet to exact Speech-to-Text segment bounds."""

        def normalize(text: str) -> str:
            return re.sub(r"[^a-z0-9\s]", "", (text or "").lower())

        segments = transcript_data.get("segments", [])
        if not segments:
            return analysis_results

        norm_segments = [
            {
                "start": seg.get("start", 0.0),
                "end": seg.get("end", 0.0),
                "norm": normalize(seg.get("text", "")),
            }
            for seg in segments
        ]

        updated = []
        for candidate in analysis_results.get("shorts_candidates") or []:
            quote = (candidate.get("transcript_snippet") or candidate.get("reason") or "").strip()
            if not quote:
                updated.append(candidate)
                continue

            target_duration = max(4.0, min(20.0, len(quote.split()) / 2.6))
            normalized_quote = normalize(quote)
            best = {"score": -1.0, "start": 0.0, "end": 0.0, "text": ""}

            for i in range(len(norm_segments)):
                start_t = norm_segments[i]["start"]
                end_t = start_t
                buf = []
                j = i
                while j < len(norm_segments) and end_t - start_t < target_duration * 1.25:
                    buf.append(norm_segments[j]["norm"])
                    end_t = norm_segments[j]["end"]
                    window = " ".join(buf)
                    similarity = difflib.SequenceMatcher(None, window, normalized_quote).ratio()
                    duration = max(0.1, end_t - start_t)
                    dur_score = 1.0 - min(1.0, abs(duration - target_duration) / target_duration)
                    score = 0.8 * similarity + 0.2 * dur_score
                    if score > best["score"]:
                        best = {"score": score, "start": start_t, "end": end_t, "text": window}
                    j += 1

            pad = 0.5
            new_score = round(best["score"], 3)
            if (
                candidate.get("start_time") is None
                or candidate.get("end_time") is None
                or new_score >= candidate.get("alignment_score", 0.0) + 0.05
            ):
                candidate["start_time"] = round(max(0.0, best["start"] - pad), 2)
                candidate["end_time"] = round(best["end"] + pad, 2)
                candidate["matched_text"] = best["text"]
                candidate["alignment_score"] = new_score

            updated.append(candidate)

        analysis_results["shorts_candidates"] = updated
        return analysis_results
