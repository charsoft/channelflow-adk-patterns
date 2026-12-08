# ChannelFlow — Multi-Agent ADK Architecture Patterns

> **From Prototype to Production with Google ADK & Google Cloud**
>
> **Live Interactive Architecture Demo:** [channelflow.charsoft.ai/#/system-flow](https://channelflow.charsoft.ai/#/system-flow)

ChannelFlow is a production multi-agent application running on Google Cloud Run that transforms a single YouTube video into a multi-channel marketing campaign (word-timestamped transcripts, Shorts clips, social copy, thumbnails, quote graphics, and Remotion-rendered animated visuals).

The full commercial application lives in a private repository. **This public companion repo curates the core ADK-patterned orchestration, cloud persistence, model routing, and agent modules** to illustrate how an event-driven multi-agent prototype is hardened for Cloud Run production.

---

## Architecture at a Glance

Click through the interactive diagram (including live pipeline simulation and Firestore/GCS data-flow inspection) at **[channelflow.charsoft.ai/#/system-flow](https://channelflow.charsoft.ai/#/system-flow)**.

```mermaid
flowchart LR
    U[YouTube URL / Upload] --> A1[01 IngestionAgent]
    A1 -->|NewVideoDetected| A2[02 TranscriptionAgent]
    A2 -->|TranscriptReady| A3[03 AnalysisAgent]
    A3 -->|ContentAnalysisComplete| A4[04 CopywriterAgent]
    A4 -->|CopyReady| A5[05 VisualsAgent]
    A5 -->|VisualsReady| A6A[06A RemotionAgent]
    A5 -->|VisualsReady| A6B[06B PublisherAgent]

    subgraph GCP["Shared GCP Data & AI Layer"]
        FS[(Cloud Firestore\nState · Sessions · CAS Locks)]
        GCS[(Cloud Storage\nVideo · Transcripts · Media)]
        AI[Google AI & Cloud Run\nGemini · Imagen · STT · Remotion]
    end

    A1 -.-> FS & GCS
    A2 -.-> FS & GCS & AI
    A3 -.-> FS & GCS & AI
    A4 -.-> FS & GCS & AI
    A5 -.-> FS & GCS & AI
    A6A -.-> FS & GCS & AI
    A6B -.-> FS & GCS
```

### The 7 Specialized Agents

| Stage | Agent | Responsibility | Emitted Event |
| :--- | :--- | :--- | :--- |
| **01** | `IngestionAgent` | Fetches YouTube metadata (oEmbed / Data API) or manual upload fallback; initializes Firestore record & stages raw video in GCS | `NewVideoDetected` |
| **02** | `TranscriptionAgent` | Extracts audio via FFmpeg + Google Cloud Speech-to-Text for word-level timestamps; offloads JSON transcript to GCS | `TranscriptReady` |
| **03** | `AnalysisAgent` | Uses Gemini to extract key themes, quotes, bullet summaries & Shorts candidates; deterministically grounds timestamps to Speech-to-Text segments | `ContentAnalysisComplete` |
| **04** | `CopywriterAgent` | Generates multi-channel copy (YouTube, LinkedIn, Facebook, Instagram, newsletter) using Gemini JSON mode | `CopyReady` |
| **05** | `VisualsAgent` | Pairs a Gemini Creative Director with Imagen (text-free art) and Gemini Image (quote cards) with history-aware context | `VisualsReady` |
| **06A** | `RemotionAgent` *(parallel)* | Subscribes to `VisualsReady` and delegates motion-graphics rendering (quote MP4s, B-roll, kinetic type, Shorts overlays) to a dedicated Cloud Run microservice | `AnimatedVisualsReady` |
| **06B** | `PublisherAgent` *(parallel)* | Subscribes to `VisualsReady` in parallel to validate campaign readiness and finalize publication state | Campaign Published |

---

## Prototype → Production Patterns in This Repo

Each file in `patterns/` highlights a concrete shift required to move a local multi-agent prototype into Cloud Run production:

| Production Challenge | Prototype Approach | Production Pattern in ChannelFlow | Reference Code |
| :--- | :--- | :--- | :--- |
| **Stateless Containers** | In-memory dicts & local temp files | ADK `BaseSessionService` & `BaseArtifactService` backed by Firestore; heavy binaries offloaded to GCS with `gs://` URI handoffs | [firestore_session_service.py](patterns/adk_persistence/firestore_session_service.py)<br>[firestore_artifact_service.py](patterns/adk_persistence/firestore_artifact_service.py) |
| **Multi-Instance Concurrency** | Unprotected sequential scripts | Async `EventBus` with `ContextVar` root tracking + Firestore `@async_transactional` compare-and-set (`claim_pipeline`) lock across Cloud Run replicas | [event_bus.py](patterns/orchestration/event_bus.py)<br>[pipeline_guard.py](patterns/orchestration/pipeline_guard.py) |
| **Event Choreography & Fan-Out** | Direct agent-to-agent calls | Typed dataclass domain events enabling parallel fan-out after `VisualsReady` (`RemotionAgent` + `PublisherAgent`) | [events.py](patterns/orchestration/events.py)<br>[remotion_agent.py](patterns/agents/remotion_agent.py) |
| **Model Drift & Portability** | Hardcoded model strings | Startup `ModelResolver` switching cleanly between Vertex AI (ADC) and Developer API with role scoring and fallback chains | [model_resolver.py](patterns/model_routing/model_resolver.py) |
| **LLM Output Grounding & Idempotency** | Blindly trusting LLM timestamps & re-running everything on error | Per-stage completion checks (independent stage replay) + deterministic transcript alignment (`_align_shorts_candidates`) | [analysis_agent.py](patterns/agents/analysis_agent.py) |

### Data Store Separation Strategy

- **Cloud Firestore** — Hot operational state: video lifecycle status (streamed live to the UI via SSE), ADK session & artifact records, structured insights, marketing copy, asset URI pointers, and transactional `pipeline_running` concurrency locks.
- **Google Cloud Storage (GCS)** — Heavy media & artifacts: raw source MP4s, word-timestamped transcript JSONs, Imagen thumbnails, quote cards, and rendered Remotion/FFmpeg clips. Events and Firestore documents only carry `gs://` pointers so containers stay lean.

---

## What's Next: Agent Observability & Enterprise Guardrails

ChannelFlow intentionally started as a rapid prototype-to-production build focused on core multi-agent orchestration, durable GCP persistence, and Cloud Run deployment. **Two major production-maturity layers are explicitly NOT yet implemented here and are next on the roadmap:**

1. **Modern Agent Observability & Structured Logging**
   - Replacing `print()` diagnostics with structured JSON logging correlated by `invocation_id` / `video_id`, OpenTelemetry GenAI semantic conventions (spans per agent stage, LLM call, token count, latency, and GCS/Firestore I/O), and Cloud Trace / Cloud Monitoring dashboards.
   - Adding automated trajectory & output evaluation suites (ADK Evals) to catch prompt/model regressions before deploy.
2. **Enterprise Guardrails & Policy Enforcement**
   - Adding pre- and post-model safety/policy gates (e.g., **Vertex AI Model Armor** / ADK `before_model_callback` & `after_model_callback` hooks) for prompt-injection defense, PII redaction, and brand-compliance validation.
   - Per-tenant cost/token budgets, circuit breakers, and dead-letter queues for failed stage events.

See **[docs/ROADMAP_OBSERVABILITY_GUARDRAILS.md](docs/ROADMAP_OBSERVABILITY_GUARDRAILS.md)** for the concrete implementation blueprint showing how both layers slot cleanly into ChannelFlow's existing ADK callbacks and EventBus without rewriting agents.

---

## License

Apache License 2.0 — see [LICENSE](LICENSE).
