"""Startup model resolver for Gemini & Imagen roles across Vertex AI and Developer API.

Production pattern:
- Prevents hardcoded model strings from breaking multi-agent services when models evolve.
- Cleanly switches between Vertex AI (ADC + project/region on Cloud Run) and Developer API
  via a single environment flag (GENAI_USE_VERTEXAI).
- Resolves specialized model roles once at startup (text reasoning, text-free Imagen art,
  and text-in-image quote cards) with discovery scoring and explicit fallback chains.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Optional

from google import genai


@dataclass(frozen=True)
class ResolvedModels:
    text_model: str
    imagen_model: str
    quote_image_model: str
    discovered_model_names: list[str]
    resolver_mode: str  # "vertexai" | "api_key"


def _bool_env(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "y", "on")


def create_genai_client() -> tuple[genai.Client, str]:
    """Create a google-genai client using Vertex AI ADC (Cloud Run) or API key (local dev)."""
    if _bool_env("GENAI_USE_VERTEXAI", False):
        project = os.getenv("GOOGLE_CLOUD_PROJECT")
        location = os.getenv("GCP_REGION") or os.getenv("LOCATION")
        if not project or not location:
            raise RuntimeError(
                "GENAI_USE_VERTEXAI=true requires GOOGLE_CLOUD_PROJECT and GCP_REGION/LOCATION."
            )
        return genai.Client(vertexai=True, project=project, location=location), "vertexai"

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set (and GENAI_USE_VERTEXAI is false).")
    return genai.Client(api_key=api_key), "api_key"


def _safe_model_name(model_obj) -> Optional[str]:
    if model_obj is None:
        return None
    name = getattr(model_obj, "name", None)
    if isinstance(name, str) and name.strip():
        return name.strip()
    if isinstance(model_obj, str) and model_obj.strip():
        return model_obj.strip()
    return str(model_obj).strip() or None


def list_model_names(client: genai.Client) -> list[str]:
    try:
        seen: set[str] = set()
        names: list[str] = []
        for m in client.models.list():
            n = _safe_model_name(m)
            if n and n not in seen:
                seen.add(n)
                names.append(n)
        return names
    except Exception:
        return []


def _split_csv(raw: str) -> list[str]:
    return [p.strip() for p in (raw or "").split(",") if p.strip()]


def _score_text_model(name: str) -> tuple[int, int, int]:
    """Higher tuple wins: Gemini family > tier (pro/flash/lite) > semantic version."""
    n = name.lower()
    family = 10 if "gemini" in n else 0
    tier = 30 if "pro" in n else 20 if "flash" in n else 10 if "lite" in n else 0
    match = re.search(r"(\d+)\.(\d+)", n)
    ver = int(match.group(1)) * 100 + int(match.group(2)) if match else 0
    return (family, tier, ver)


def _score_image_model(name: str, mode: str) -> tuple[int, int]:
    n = name.lower()
    if mode == "vertexai":
        return (10 if "imagegeneration@" in n else 0, 1 if "@006" in n else 0)
    family = 10 if "imagen" in n else 0
    match = re.search(r"imagen-(\d+)", n)
    ver = int(match.group(1)) if match else 0
    return (family, ver)


def resolve_models(
    client: genai.Client,
    *,
    mode: str,
    text_model_override: str | None = None,
    imagen_model_override: str | None = None,
    quote_image_model_override: str | None = None,
) -> ResolvedModels:
    """Resolve text, Imagen, and quote-image model roles once at startup.

    Priority per role:
      1. Explicit override / *_MODEL_NAME env var
      2. *_MODEL_PREFERRED env var
      3. Live discovery & scoring via client.models.list()
      4. *_MODEL_FALLBACKS env var or minimal safe default
    """
    discovered = list_model_names(client)

    # 1. Text reasoning model
    text_name = (text_model_override or os.getenv("GEMINI_MODEL_NAME") or "").strip()
    if not text_name:
        text_name = (os.getenv("GEMINI_MODEL_PREFERRED") or "").strip()
    if not text_name:
        candidates = [n for n in discovered if "gemini" in n.lower()]
        if candidates:
            text_name = sorted(candidates, key=_score_text_model, reverse=True)[0]
        else:
            fallbacks = _split_csv(os.getenv("GEMINI_MODEL_FALLBACKS", "")) or ["gemini-flash-latest"]
            text_name = fallbacks[0]

    # 2. Imagen (text-free visual) model
    imagen_name = (imagen_model_override or os.getenv("IMAGEN_MODEL_NAME") or "").strip()
    if (
        imagen_name
        and ("imagen-3" in imagen_name.lower() or "imagegeneration@" in imagen_name.lower())
        and mode != "vertexai"
    ):
        imagen_name = "imagen-4.0-fast-generate-001"

    if not imagen_name:
        imagen_name = (os.getenv("IMAGEN_MODEL_PREFERRED") or "").strip()
    if not imagen_name and discovered:
        candidates = [
            n
            for n in discovered
            if ("imagegeneration@" in n.lower() or "imagen" in n.lower())
            if mode == "vertexai" or "imagen" in n.lower()
        ]
        if candidates:
            imagen_name = sorted(candidates, key=lambda n: _score_image_model(n, mode), reverse=True)[0]
    if not imagen_name:
        fallbacks = _split_csv(os.getenv("IMAGEN_MODEL_FALLBACKS", ""))
        imagen_name = fallbacks[0] if fallbacks else (
            "imagegeneration@006" if mode == "vertexai" else "imagen-4.0-fast-generate-001"
        )

    # 3. Quote-image (text-in-image) model
    quote_image_name = (quote_image_model_override or os.getenv("QUOTE_IMAGE_MODEL_NAME") or "").strip()
    if not quote_image_name:
        quote_image_name = (os.getenv("QUOTE_IMAGE_MODEL_PREFERRED") or "").strip()
    if not quote_image_name:
        candidates = [n for n in discovered if "image" in n.lower() and "gemini" in n.lower()]
        if candidates:
            quote_image_name = candidates[0]
        else:
            fallbacks = _split_csv(os.getenv("QUOTE_IMAGE_MODEL_FALLBACKS", "")) or ["gemini-flash-latest"]
            quote_image_name = fallbacks[0]

    return ResolvedModels(
        text_model=text_name,
        imagen_model=imagen_name,
        quote_image_model=quote_image_name,
        discovered_model_names=discovered,
        resolver_mode=mode,
    )
