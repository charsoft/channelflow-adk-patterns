"""Phase 2 — Real Google ADK Root Agent (extracted from ChannelFlow thumbnail workflow).

Demonstrates genuine google-adk usage:
- google.adk.agents.Agent with typed Python tool functions
- google.adk.apps.app.App packaging for Vertex AI Agent Engine deployment
"""

import os
from typing import Any, Dict, List, Optional

from google.adk.agents import Agent
from google.adk.apps.app import App

# In the private charsoft-agents microservice, ThumbnailService handles Imagen / Gemini
# image rendering, speaker reference lookup, and GCS upload. A protocol/placeholder is
# kept here so this showcase stays self-contained and free of private bucket/brand config.
thumbnail_service: Any = None


async def generate_youtube_thumbnail(
    video_id: str,
    video_title: str,
    hooks: Optional[List[str]] = None,
    key_themes: Optional[List[str]] = None,
    variant: str = "speaker",
    speaker: Optional[str] = None,
    model: Optional[str] = "gemini-3.1-flash-image",
    selected_hook: Optional[str] = None,
) -> Dict[str, Any]:
    """Generate a 16:9 high-CTR YouTube thumbnail image for a video."""
    if thumbnail_service is None:
        raise RuntimeError("Configure thumbnail_service before executing image generation.")
    return await thumbnail_service.generate_thumbnail(
        video_id=video_id,
        video_title=video_title,
        hooks=hooks or [],
        key_themes=key_themes or [],
        variant=variant,
        speaker=speaker,
        model_name=model or "gemini-3.1-flash-image",
        selected_hook=selected_hook,
    )


def build_thumbnail_prompt(
    video_title: str,
    hooks: Optional[List[str]] = None,
    key_themes: Optional[List[str]] = None,
    variant: str = "speaker",
    speaker: str = "Host",
) -> Dict[str, str]:
    """Construct a composition-safe thumbnail prompt without invoking image generation."""
    if thumbnail_service is None:
        prompt = f"16:9 {variant} thumbnail for '{video_title}' featuring {speaker}"
    else:
        prompt = thumbnail_service.build_thumbnail_prompt(
            video_title=video_title,
            hooks=hooks or [],
            key_themes=key_themes or [],
            variant=variant,
            speaker=speaker,
        )
    return {
        "prompt": prompt,
        "variant": variant,
        "speaker": speaker,
        "video_title": video_title,
    }


def suggest_thumbnail_strategy(
    video_title: str,
    key_themes: Optional[List[str]] = None,
) -> Dict[str, str]:
    """Analyze video title and themes to recommend speaker framing and visual variant."""
    if thumbnail_service is None:
        suggested_speaker = "Host"
        suggested_variant = "concept" if (key_themes and len(key_themes) >= 3) else "speaker"
    else:
        suggested_speaker = thumbnail_service.detect_speaker(video_title)
        suggested_variant = thumbnail_service.suggest_variant(video_title, key_themes or [])
    return {
        "suggested_speaker": suggested_speaker,
        "suggested_variant": suggested_variant,
        "video_title": video_title,
    }


root_agent = Agent(
    model=os.getenv("ADK_MODEL_NAME", "gemini-2.5-flash"),
    name="youtube_thumbnail_agent",
    description=(
        "Dedicated ADK agent that crafts 16:9 YouTube thumbnails with speaker-led, "
        "concept-led, or text-first variants."
    ),
    instruction=(
        "You are the YouTube Thumbnail Agent for ChannelFlow. "
        "Use the available tools to recommend thumbnail strategies, build composition-safe "
        "image prompts, and generate production-ready 16:9 thumbnails."
    ),
    tools=[generate_youtube_thumbnail, build_thumbnail_prompt, suggest_thumbnail_strategy],
)

app = App(root_agent=root_agent, name="youtube_thumbnail_app")
