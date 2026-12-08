# ChannelFlow — From Custom Python Multi-Agent Pipeline to Google ADK & Vertex AI Agent Engine

> **Live Interactive Architecture Demo:** [channelflow.charsoft.ai/#/system-flow](https://channelflow.charsoft.ai/#/system-flow)

This public companion repository documents a real two-phase architectural journey on Google Cloud:

1. **Phase 1 (`patterns/` — ChannelFlow Custom Multi-Agent Pipeline):** A production multi-stage Python video-to-campaign workflow built on Cloud Run, `google-genai`, Cloud Firestore, and Cloud Storage using **custom async event-driven orchestration**—and an explicit architectural mapping showing how those patterns relate to Google ADK concepts (and where custom orchestration hits friction).
2. **Phase 2 (`phase2_adk_agent_engine/` — Real Google ADK + Vertex AI Agent Engine Extraction):** Extracting the thumbnail workflow out of ChannelFlow into a dedicated, genuine **`google-adk`** (`Agent`, `App`) microservice deployed via **`AdkApp` on Vertex AI Agent Engine**, complete with `GcsArtifactService`, **OpenTelemetry Cloud Trace + Cloud Logging** (`gen_ai.usage.*` token & span telemetry), and structured feedback logging.

> **Implementation Status & Boundaries (Transparency Note):**
> - **Phase 1 (`channelFlow`) is NOT an ADK `Runner` runtime.** Its 7 stages are custom Python classes calling `google-genai` and GCP clients directly. `EventBus` dispatches subscribers sequentially; `asyncio.gather` concurrency runs *inside* visual/Remotion rendering batches; `PublisherAgent` currently simulates publish readiness; and the local `FirestoreSessionService` / `FirestoreArtifactService` classes are standalone reference adapters rather than active runtime callers inside the 7-stage loop.
> - **Phase 2 (`charsoft-agents` excerpt in `phase2_adk_agent_engine/`) IS a real `google-adk` + Vertex AI Agent Engine implementation** using `google.adk.agents.Agent`, `google.adk.apps.app.App`, `google.adk.artifacts.GcsArtifactService`, `vertexai.agent_engines.templates.adk.AdkApp`, and OpenTelemetry `CloudTraceSpanExporter`.

---

## Architecture Evolution

```mermaid
flowchart LR
    subgraph P1["Phase 1: ChannelFlow (Custom Python + google-genai on Cloud Run)"]
        U[YouTube URL / Upload] --> A1[01 Ingestion]
        A1 -->|NewVideoDetected| A2[02 Transcription]
        A2 -->|TranscriptReady| A3[03 Analysis]
        A3 -->|ContentAnalysisComplete| A4[04 Copywriter]
        A4 -->|CopyReady| A5[05 Visuals]
        A5 -->|VisualsReady| A6A[06A Publisher\nSimulated Readiness]
        A5 -->|VisualsReady| A6B[06B Remotion\nCloud Run Renderer]
    end

    subgraph P2["Phase 2: Extracted ADK Microservice (Vertex AI Agent Engine)"]
        AE[AdkApp / AgentEngineApp] --> ADK[google.adk Agent\nyoutube_thumbnail_agent]
        ADK --> T1[suggest_thumbnail_strategy]
        ADK --> T2[build_thumbnail_prompt]
        ADK --> T3[generate_youtube_thumbnail]
        AE --> OTEL[OpenTelemetry\nCloud Trace + Cloud Logging]
        AE --> ART[GcsArtifactService]
    end

    A5 -.->|"Extracted & modernized\ninto real google-adk"| AE
```

---

## Phase 1: ChannelFlow Custom Patterns Mapped to Google ADK

| ChannelFlow Pattern | Closest ADK Concept | Important Boundary / Lesson Learned | Reference Code |
| :--- | :--- | :--- | :--- |
| 7 specialized stage classes (`Ingestion` → `Remotion`) | `LlmAgent` / `BaseAgent` | Custom Python classes using `google-genai` directly, not ADK `BaseAgent` subclasses. | [analysis_agent.py](patterns/agents/analysis_agent.py)<br>[remotion_agent.py](patterns/agents/remotion_agent.py) |
| Typed dataclass domain events on async `EventBus` | `SequentialAgent` / ADK Event stream | Subscriber handlers are awaited sequentially in registration order; not ADK `Runner` execution. | [event_bus.py](patterns/orchestration/event_bus.py)<br>[events.py](patterns/orchestration/events.py) |
| Concurrent quote/image rendering batches | `ParallelAgent` | Uses `asyncio.gather(..., return_exceptions=True)` inside rendering stages rather than ADK `ParallelAgent` or parallel event dispatch. | [remotion_agent.py](patterns/agents/remotion_agent.py) |
| Transactional Firestore pipeline guard | Durable runner lease / state lock | `@firestore.async_transactional` compare-and-set (`claim_pipeline`) + `last_update_time` optimistic concurrency prevents duplicate Cloud Run runs. | [pipeline_guard.py](patterns/orchestration/pipeline_guard.py) |
| Local Firestore session & artifact adapters | `SessionService` & `ArtifactService` | Standalone adapters implementing ADK-shaped interfaces; active Phase 1 stages write directly to Firestore & GCS (`gs://` URIs). | [firestore_session_service.py](patterns/adk_persistence/firestore_session_service.py)<br>[firestore_artifact_service.py](patterns/adk_persistence/firestore_artifact_service.py) |
| Startup role-based `ModelResolver` | Model registry / provider config | Supports Vertex AI ADC vs. Developer API discovery & fallbacks; Phase 1 `AnalysisAgent`/`CopywriterAgent` still instantiate API-key clients directly. | [model_resolver.py](patterns/model_routing/model_resolver.py) |
| Deterministic Shorts timestamp alignment | Tool / post-processing grounding | Grounds LLM-suggested quote snippets onto exact Cloud Speech-to-Text word segments rather than trusting raw LLM timestamps. | [analysis_agent.py](patterns/agents/analysis_agent.py) |

---

## Phase 2: Real Google ADK + Vertex AI Agent Engine (`phase2_adk_agent_engine/`)

Moving from custom orchestration in Phase 1 to **Google ADK on Vertex AI Agent Engine** eliminated manual runner plumbing and added built-in observability and artifact lifecycle management:

- **[agent.py](phase2_adk_agent_engine/agent.py)** — Defines a real `google.adk.agents.Agent` (`youtube_thumbnail_agent`) wrapped in `google.adk.apps.app.App` with 3 typed tool functions (`suggest_thumbnail_strategy`, `build_thumbnail_prompt`, `generate_youtube_thumbnail`).
- **[agent_engine_app.py](phase2_adk_agent_engine/agent_engine_app.py)** — Wraps the ADK `App` in `vertexai.agent_engines.templates.adk.AdkApp`, configuring `GcsArtifactService` (with `InMemoryArtifactService` local fallback), attaching an OpenTelemetry `BatchSpanProcessor`, and registering a custom `register_feedback` operation.
- **[tracing.py](phase2_adk_agent_engine/tracing.py)** — Custom `CloudTraceLoggingSpanExporter(CloudTraceSpanExporter)` that captures GenAI semantic attributes (`gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.agent.name`, `gcp.vertex.agent.event_id`), sanitizes nested dict attributes safely, and writes trace-correlated structured summaries to Google Cloud Logging.
- **[pyproject.toml](phase2_adk_agent_engine/pyproject.toml)** — Explicit `google-adk`, `google-cloud-aiplatform[evaluation,agent-engines]`, `opentelemetry-exporter-gcp-trace`, and `google-cloud-logging` dependencies.

---

## What's Next: Unified Observability & Enterprise Guardrails

While Phase 2 (`charsoft-agents`) already implements OpenTelemetry Cloud Trace + structured feedback logging on Vertex AI Agent Engine, **ChannelFlow's 7-stage pipeline does not yet have unified agent observability or enterprise guardrails (such as Vertex AI Model Armor or ADK `before_model_callback` / `after_model_callback` policy gates).**

See **[docs/ROADMAP_OBSERVABILITY_GUARDRAILS.md](docs/ROADMAP_OBSERVABILITY_GUARDRAILS.md)** for the concrete blueprint covering:
1. Unifying OpenTelemetry GenAI spans & structured correlation logging across Phase 1 Cloud Run services and Phase 2 Agent Engine.
2. Adding enterprise guardrails (Model Armor prompt-injection/PII screening, ADK model callbacks, per-tenant token/render budgets, and CI evaluation gates).

---

## License

Apache License 2.0 — see [LICENSE](LICENSE).
