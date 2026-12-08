# Next Phase Blueprint: Unified Observability & Enterprise Guardrails

ChannelFlow's **Phase 2** extraction (`phase2_adk_agent_engine/`) already implements genuine **`google-adk` + Vertex AI Agent Engine** with **OpenTelemetry Cloud Trace + trace-correlated Cloud Logging** (`CloudTraceLoggingSpanExporter`) and structured user/evaluator feedback logging (`register_feedback`).

**Phase 1** (ChannelFlow's 7-stage custom Python pipeline on Cloud Run) does **not** yet have unified agent observability/structured logging or enterprise guardrails. Below is the blueprint for bringing both phases onto a single enterprise-ready standard.

---

## 1. Unified Agent Observability, Structured Logging & Evals

### Current State
- **Phase 2 (`charsoft-agents` / Agent Engine):** OpenTelemetry `BatchSpanProcessor` + `CloudTraceLoggingSpanExporter` emitting `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.agent.name`, and `gcp.vertex.agent.event_id` to Cloud Trace and Cloud Logging, plus ADK evaluation notebooks and load tests.
- **Phase 1 (`channelFlow` / Cloud Run):** Real-time user progress via SSE + Firestore status fields; backend diagnostics still rely on stdout `print()` logs.

### Next Upgrade
1. **Extend OpenTelemetry GenAI Spans Across Phase 1 Stages**
   - Wrap `EventBus._publish()` and each Cloud Run stage handler in OpenTelemetry spans carrying `video_id`, `stage.name`, `event.type`, and model token usage, reusing `CloudTraceLoggingSpanExporter` so FastAPI, Remotion Cloud Run, and Agent Engine traces connect in one Cloud Trace waterfall.
2. **Structured Correlation Logging**
   - Replace ad-hoc `print()` calls in Phase 1 with structured JSON logging (`google-cloud-logging`) correlated by `trace`, `span_id`, and `video_id`.
3. **CI Evaluation & Regression Gates**
   - Promote ADK evaluation datasets (schema validity, Shorts timestamp alignment scores, thumbnail strategy checks) into automated GitHub Actions pre-deploy checks.

---

## 2. Enterprise Guardrails & Governance

### Current State
- Owner-scoped Firestore authorization (`owned_video`), transactional pipeline locks (`claim_pipeline`), optimistic concurrency (`checked_update`), and deterministic transcript-timestamp grounding (`_align_shorts_candidates`).
- **Not yet implemented:** automated prompt-injection screening, PII redaction, Model Armor policy gates, or per-tenant cost caps.

### Next Upgrade
1. **Input / Output Policy Gates (ADK Callbacks + Model Armor)**
   - Enforce centralized pre- and post-model checks via ADK `before_model_callback` / `after_model_callback` calling **Google Cloud Model Armor** for:
     - Prompt-injection & jailbreak screening on untrusted YouTube transcripts and titles.
     - PII / Sensitive Data Protection (SDP) redaction prior to social copy generation.
     - Content-safety & brand-policy checks on image prompts before invoking Imagen.
2. **Cost, Quota & Reliability Controls**
   - Per-user / per-video token and image-render budgets checked before dispatching downstream visual and Remotion rendering stages.
   - Bounded retries with jitter and Cloud Tasks / Pub/Sub dead-letter handling so transient failures recover cleanly.
3. **Human-in-the-Loop Audit Trail**
   - Persist prompt versions, resolved model IDs, and guardrail verdicts alongside each generated asset before replacing `PublisherAgent`'s current simulated publish step with live external channel distribution.
